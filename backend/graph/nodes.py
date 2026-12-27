"""Each node consumes a typed state and returns a partial update.

Only Runtime holds non-serializable resources. The caller owns the exclusive
Workspace and the callbacks for streaming and human decisions.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any, TypedDict

from backend.config import Settings
from backend.engine.context import Context, production, select_context
from backend.engine.feedback import analyze
from backend.engine.local import synthesize
from backend.engine.remote import ModelFailure, Proposal, complete
from backend.indexer import RepoIndex
from backend.sandbox import TestResult, Workspace
from backend.sandbox.patch import PatchError, Receipt, apply_diff

from .types import Attempt, Event, Node, Report, RunRequest, Status

Approval = Callable[[int, str], bool]


class State(TypedDict, total=False):
    searches: int
    refetch: bool
    visited: tuple[str, ...]
    index: RepoIndex
    baseline: TestResult
    context: Context
    proposal: Proposal | None
    evidence: str
    previous: str
    attempts: list[Attempt]
    latest: TestResult
    status: Status
    summary: str
    report: Report


@dataclass
class Runtime:
    request: RunRequest
    issue: str
    workspace: Workspace
    settings: Settings
    runner: str
    engine: str
    emit: Callable[[Event], None]
    approve: Approval | None
    cancelled: Callable[[], bool]
    started: float
    seq: int = 0
    node: Node = "INDEX_REPO"
    number: int = 0
    provisional: Receipt | None = None

    @property
    def limit(self) -> int:
        return self.request.max_attempts if self.request.strategy == "RepoPilot-Full" else 1

    def elapsed(self) -> int:
        return int((perf_counter() - self.started) * 1000)

    def log(self, message: str, kind: str = "info", **data: Any) -> None:
        self.seq += 1
        self.emit(
            Event(
                seq=self.seq,
                node=self.node,
                kind=kind,
                attempt=self.number,
                message=message,
                elapsed_ms=self.elapsed(),
                data=data,
            )
        )

    def tests(self, trace_files: tuple[str, ...] = ()) -> TestResult:
        result = self.workspace.run_pytest(
            timeout=self.request.timeout,
            on_line=lambda line: self.log(line, "line"),
            **({"trace_files": trace_files} if trace_files else {}),
        )
        self.log(
            f"{len(result.passed)} passed · {len(result.failed)} failed",
            passed=result.passed,
            failed=result.failed,
            skipped=result.skipped,
            duration_ms=result.duration_ms,
            returncode=result.returncode,
            timed_out=result.timed_out,
        )
        return result


def index_repo(state: State, rt: Runtime) -> State:
    index = RepoIndex.build(rt.workspace.root, version=rt.request.version)
    rt.log(
        f"索引 {len(index.files)} 个文件 · {len(index.symbols)} 个符号",
        graph=index.as_dict(),
        repo_map=index.repo_map(),
    )
    return {"index": index, "attempts": []}


def reproduce_bug(state: State, rt: Runtime) -> State:
    trace_files = ()
    if rt.request.strategy == "RepoPilot-Full" and rt.request.version == "v3":
        trace_files = tuple(path for path in state["index"].candidate_files if production(path))
    result = rt.tests(trace_files)
    if result.returncode == 0 and result.passed and not result.failed:
        return {"baseline": result, "status": "clean", "summary": "原始测试已通过，无需修复。"}
    if result.timed_out or result.returncode not in {1, 2} or not result.failed:
        return {"baseline": result, "status": "error", "summary": "基线超时或未能复现有效失败。"}
    if any("::" not in name and not name.endswith(".py") for name in result.failed):
        return {"baseline": result, "status": "error", "summary": "无法将收集失败定位到测试文件。"}
    if rt.request.strategy == "RepoPilot-Full" and rt.request.version != "v1":
        clue = analyze(
            result.output,
            result.failed,
            [],
            rt.request.version,
            files=state["index"].candidate_files,
        )
        if rt.request.version == "v3":
            n = sum(len(lines) for lines in result.spectrum.values())
            rt.log(
                f"基线覆盖 {n} 行生产代码 · " + (clue.query or "无生产栈帧"),
                evidence=clue.query,
                covered_lines=n,
            )
        else:
            rt.log("复现线索 · " + clue.query, evidence=clue.query)
        return {"baseline": result, "evidence": clue.query}
    return {"baseline": result}


def localize(state: State, rt: Runtime) -> State:
    visited = state.get("visited", ())
    ctx = select_context(
        state["index"],
        rt.issue,
        rt.request.strategy,
        rt.request.version,
        state.get("evidence", ""),
        visited=visited,
        focus=state["attempts"][-1].target
        if state["attempts"] and not state.get("refetch")
        else "",
        spectrum=state["baseline"].spectrum,
        failed_count=len(state["baseline"].failed),
    )
    rt.log(
        "定位 " + " · ".join(s.key for s in ctx.snippets),
        targets=[s.key for s in ctx.snippets],
        context_tokens=ctx.tokens,
        full_tokens=ctx.full_tokens,
    )
    return {
        "context": ctx,
        "visited": (*visited, *(s.key for s in ctx.snippets)),
        "searches": state.get("searches", 0) + 1,
        "refetch": False,
    }


def plan_patch(state: State, rt: Runtime) -> State:
    ctx = state["context"]
    if not ctx.snippets:
        return {"status": "failed", "summary": "未找到可编辑的生产源码。"}
    if rt.engine == "remote":
        rt.log("将选中片段与问题描述交给已配置的模型。")
        return {}
    tried = {a.diff for a in state["attempts"]}
    proposal = synthesize(
        state["index"],
        ctx,
        rt.issue,
        rt.request.version,
        tried,
        evidence=state.get("evidence", ""),
        **(
            {
                "history": tuple(state["attempts"]),
                "baseline_failed": tuple(state["baseline"].failed),
            }
            if rt.request.version == "v3"
            else {}
        ),
    )
    if proposal is None:
        files = state["index"].candidate_files
        if (
            rt.request.version == "v3"
            and state["searches"] < rt.limit
            and any(
                symbol.id not in state["visited"]
                and symbol.kind != "class"
                and production(symbol.path)
                and symbol.path in files
                for symbol in state["index"].symbols
            )
        ):
            rt.log("当前片段无可用修改，使用剩余定位轮次检查其他函数。")
            return {"refetch": True, "proposal": None}
        return {"status": "failed", "summary": "已有规则未找到新的补丁候选。"}
    rt.log(
        proposal.reason,
        rule=proposal.rule,
        target=proposal.target,
        **({"candidates": list(proposal.candidates)} if proposal.candidates else {}),
    )
    return {"proposal": proposal}


def generate_diff(state: State, rt: Runtime) -> State:
    proposal = state.get("proposal")
    if rt.engine == "remote":
        try:
            proposal = complete(rt.settings, state["context"], rt.issue, state.get("previous", ""))
        except ModelFailure as exc:
            return {"status": "error", "summary": str(exc)}
    if not proposal:
        return {"status": "error", "summary": "未获得补丁。"}
    attempt = Attempt(
        number=rt.number, target=proposal.target, rule=proposal.rule, diff=proposal.diff
    )
    rt.log(proposal.reason, target=proposal.target, rule=proposal.rule, diff=proposal.diff)
    return {"attempts": [*state["attempts"], attempt]}


def hitl_approval(state: State, rt: Runtime) -> State:
    if rt.request.hitl:
        rt.log("等待人工批准", "approval")
        accepted = rt.approve is not None and rt.approve(rt.number, state["attempts"][-1].diff)
        if rt.cancelled():
            return {"status": "cancelled", "summary": "已取消本次运行。"}
        if not accepted:
            return {"status": "rejected", "summary": "补丁未获批准，本轮未应用。"}
    rt.log("已人工批准" if rt.request.hitl else "按配置自动验证", approved=True)
    return {}


def apply_and_verify(state: State, rt: Runtime) -> State:
    attempt = state["attempts"][-1].model_copy()
    receipt = None
    result = TestResult(-1, "")
    try:
        receipt = apply_diff(rt.workspace.root, attempt.diff)
        attempt.applied = True
        for path in receipt.paths:
            compile(rt.workspace.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
        attempt.syntax_ok = True
        result = rt.tests()
        base = state["baseline"]
        attempt.failures = result.failed
        # A formerly green test that vanished or started skipping is also a regression.
        observed = set(result.passed)
        attempt.regressions = sorted(set(base.passed) - observed)
        # A collection error names a module, not a test. Require a passing item
        # from that exact file even if pytest exits zero after a module-level skip.
        exercised = {name.partition("::")[0] for name in observed if "::" in name}
        missing = set(base.failed) - observed - exercised
        attempt.passed = (
            result.returncode == 0
            and not result.failed
            and not result.timed_out
            and not attempt.regressions
            and bool(observed)
            and not missing
        )
        if result.returncode == 0 and missing:
            note = f"验证未覆盖 {len(missing)} 个基线失败项，包括 {min(missing)[:200]}。"
            rt.log(note, "line")
            result.output += "\n" + note
        attempt.detail = "pytest timeout" if result.timed_out else result.output[-1400:]
    except (PatchError, SyntaxError, UnicodeError) as exc:
        attempt.detail = f"{type(exc).__name__}: {str(exc)[:400]}"
        result = TestResult(-1, attempt.detail)
        rt.log(attempt.detail, blocked=True)
    finally:
        if receipt and not attempt.passed:
            receipt.rollback()
            attempt.rolled_back = True
    rt.log(
        "补丁验证通过" if attempt.passed else "本轮未通过，已保留原始快照",
        rolled_back=attempt.rolled_back,
        regressions=attempt.regressions,
        syntax_ok=attempt.syntax_ok,
    )
    update: State = {"attempts": [*state["attempts"][:-1], attempt], "latest": result}
    if attempt.passed:
        rt.provisional = receipt
        update.update(status="passed", summary="修复后所有测试通过，基线通过项全部保留。")
    elif rt.request.strategy != "RepoPilot-Full":
        update.update(status="failed", summary="单轮策略已完成，验证未通过。")
    return update


def self_heal_reflect(state: State, rt: Runtime) -> State:
    last = state["attempts"][-1].model_copy()
    ev = analyze(
        state["latest"].output,
        last.failures,
        last.regressions,
        rt.request.version,
        files=state["index"].candidate_files,
    )
    if rt.request.version != "v1" and not last.rolled_back:
        ev = type(ev)(ev.query, "补丁未应用，原始快照未变。" + last.detail[-180:])
    last.reflection = ev.summary
    rt.log(ev.summary, evidence=ev.query, regressions=last.regressions)
    update: State = {
        "attempts": [*state["attempts"][:-1], last],
        # All retries target the restored baseline. A failing mutant can introduce
        # unrelated stack frames, so retain original production locations in v3.
        "evidence": state.get("evidence", "") if rt.request.version == "v3" else ev.query,
        "previous": ev.summary + "\n" + last.diff,
    }
    if rt.request.version == "v3" and state.get("searches", 0) >= rt.limit > rt.number:
        update.update(
            status="failed", summary=f"已用完 {rt.limit} 轮检索，共验证 {rt.number} 个补丁。"
        )
    elif rt.number >= rt.limit:
        update.update(status="failed", summary=f"已达到 {rt.limit} 轮上限。")
    return update


def final_report(state: State, rt: Runtime) -> State:
    baseline = state.get("baseline", TestResult(-1, ""))
    context = state.get("context", Context((), 0))
    attempts = state.get("attempts", [])
    diff = export = ""
    if state["status"] == "passed" and attempts and attempts[-1].passed:
        # Keep the original proposal for audit. Local worktrees can contain
        # CRLF, BOMs or relocated lines that Git requires in the exported hunk.
        diff = attempts[-1].diff
        if rt.request.path and rt.provisional is not None:
            export = rt.provisional.git_diff()
    summary = state["summary"]
    if rt.request.path and state["status"] in {"clean", "passed"}:
        summary = "沙箱收集的测试已通过，请在项目原有 CI 中复验。"
    report = Report(
        status=state["status"],
        summary=summary,
        strategy=rt.request.strategy,
        version=rt.request.version,
        runner=rt.runner,
        engine=rt.engine,
        baseline_passed=baseline.passed,
        baseline_failed=baseline.failed,
        attempts=attempts,
        full_tokens=context.full_tokens,
        context_tokens=context.tokens,
        duration_ms=rt.elapsed(),
        diff=diff,
        export_diff=export if export != diff else "",
    )
    rt.log(report.summary, "result", report=report.model_dump())
    return {"report": report}
