"""Run a local, auditable repair without starting the HTTP server."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from .benchmark.catalog import BLIND, REPOS, available, lookup
from .config import Settings
from .graph.runner import run_repair
from .graph.types import STRATEGIES, Event, RunRequest

_EXIT = {"passed": 0, "clean": 0, "failed": 1, "rejected": 3, "error": 4, "cancelled": 130}
# Terminal escape sequences and bidi controls can obscure changes during review.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


class UsageError(Exception):
    """Static messages only. Never echo invalid arguments, credentials or model payloads."""


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise UsageError("参数不正确。运行 python -m backend --help 查看用法。")


def parser() -> argparse.ArgumentParser:
    cli = Parser(
        prog="python -m backend",
        description="RepoPilot · 在临时副本中运行 pytest 并验证补丁，原项目保持不变。",
        epilog="示例  python -m backend --case 021 --version v1 --review --patch fix.patch",
        allow_abbrev=False,
    )
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--list", action="store_true", help="列出内置项目")
    source.add_argument("--case", dest="case_id", metavar="ID", help="三位项目编号，例如 021")
    source.add_argument("--path", help="在 REPOPILOT_TRUSTED_REPOS 中登记的绝对路径")
    cli.add_argument("--issue", default="", help="故障描述，本地项目必填")
    cli.add_argument(
        "--version", choices=("v1", "v2", "v3"), default="v3", help="算法版本，默认 v3"
    )
    cli.add_argument(
        "--runner",
        choices=("auto", "langgraph", "python"),
        default="auto",
        help="默认优先使用 LangGraph",
    )
    cli.add_argument("--strategy", choices=STRATEGIES, default=STRATEGIES[-1], help="默认完整流程")
    cli.add_argument(
        "--engine",
        choices=("local", "remote"),
        default="local",
        help="默认本地。remote 会发送问题、代码片段及失败反馈到已配置端点",
    )
    cli.add_argument("--review", action="store_true", help="验证前逐轮人工批准，默认自动验证")
    cli.add_argument("--patch", type=Path, help="通过后导出到项目外的新 .patch 或 .diff 文件")
    cli.add_argument("--verbose", action="store_true", help="显示完整 pytest 输出，可能包含源代码")
    return cli


def destination(path: Path, source: Path) -> Path:
    """Preflight before running tests. The final exclusive create handles races."""
    if (
        path.suffix.lower() not in {".diff", ".patch"}
        or ":" in path.name
        or str(path).startswith(("//", "\\\\"))
        or _CONTROL.search(str(path))
    ):
        raise UsageError("导出需要本地 .patch 或 .diff 文件名。")
    try:
        target = path.parent.resolve(strict=True) / path.name
        if not target.parent.is_dir():
            raise UsageError("导出目录不存在。")
        if any(target.is_relative_to(base) for base in (source.resolve(strict=True), REPOS, BLIND)):
            raise UsageError("补丁必须保存到原项目和题库之外。")
        if os.path.lexists(target):
            raise UsageError("导出目标已存在，请选择新文件。")
    except (OSError, RuntimeError, ValueError):
        raise UsageError("无法访问导出目录。") from None
    return target


def display(message: str, key: str = "") -> None:
    if key:
        message = message.replace(key, "[已隐藏]")
    try:
        print(_CONTROL.sub(lambda m: f"\\u{ord(m[0]):04x}", message), flush=True)
    except OSError:
        # On Windows a closed downstream pipe can also surface as errno 22.
        raise BrokenPipeError from None


def review(attempt: int, diff: str) -> bool:
    try:
        answer = input(f"批准第 {attempt} 轮补丁并运行测试？[y/N] ")
    except EOFError:
        return False
    return answer.strip().casefold() in {"y", "yes", "是"}


def run(args: argparse.Namespace) -> int:
    if args.list:
        for case, _ in available().values():
            display(f"{case.id}  {case.category:10}  {case.title}")
        return 0

    try:
        request = RunRequest(
            case_id=args.case_id,
            path=args.path,
            issue=args.issue,
            hitl=args.review,
            version=args.version,
            strategy=args.strategy,
            runner=args.runner,
            engine=args.engine,
        )
    except ValidationError:
        raise UsageError("请给出三位项目编号，或使用 --path 和非空的 --issue。") from None
    try:
        settings = Settings.read()
        if request.engine == "remote":
            settings.check_endpoint()
    except (OSError, ValueError, RuntimeError):
        raise UsageError("请检查 .env 中的受信目录、模型端点和 API Key。") from None
    try:
        if request.case_id:
            case, source = lookup(request.case_id)
            title = f"{case.id} · {case.title}"
        else:
            source = settings.resolve_trusted(request.path or "")
            title = "本地项目"
    except (OSError, ValueError):
        raise UsageError("未找到项目，请检查 --list 或 REPOPILOT_TRUSTED_REPOS。") from None

    target = destination(args.patch, source) if args.patch else None
    key = settings.api_key

    def emit(event: Event) -> None:
        data = event.data
        if event.kind == "enter":
            stage = f"第 {event.attempt} 轮" if event.attempt else "基线"
            display(f"\n[{stage}] {event.node}")
        elif event.kind == "line":
            if args.verbose:
                display(event.message, key)
        elif event.kind == "info":
            if "returncode" in data:
                display(
                    f"pytest · {event.message} · exit {data['returncode']} · "
                    f"{data['duration_ms']} ms"
                )
            elif "diff" in data:
                display(data["diff"].rstrip("\n"), key)
            elif data.get("rolled_back"):
                display(f"验证失败，已回滚。新增 {len(data['regressions'])} 项回归。")
            else:
                display(event.message, key)

    display(f"RepoPilot · {title} · {request.version} · {request.strategy} · {request.engine}")
    report = run_repair(
        request, settings=settings, emit=emit, approve=review if args.review else None
    )
    display(
        f"{report.status} · {report.runner} · {len(report.attempts)} 轮 · "
        f"{report.duration_ms} ms · {report.summary}",
        key,
    )
    if target and report.status == "passed" and report.diff:
        exported = report.export_diff or report.diff
        if key and (key in report.diff or key in exported):
            display("补丁含有本机凭据，已阻止导出。")
            return 4
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(exported)
        display("补丁已导出，原项目未修改。")
    return _EXIT[report.status]


def main(argv: list[str] | None = None) -> int:
    try:
        return run(parser().parse_args(argv))
    except UsageError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 141
    except Exception:
        print("运行或导出失败，请检查运行环境和文件权限。", file=sys.stderr)
        return 4


def entry() -> int:
    for output in (sys.stdout, sys.stderr):
        if not output.isatty():
            output.reconfigure(encoding="utf-8", errors="replace")
    try:
        result = main()
    except SystemExit as exc:  # argparse --help
        result = exc.code or 0
    try:
        sys.stdout.flush()
    except OSError:
        # Suppress a second flush to the closed reader during interpreter shutdown.
        with open(os.devnull, "w") as null:
            os.dup2(null.fileno(), sys.stdout.fileno())
        return 141
    return result


if __name__ == "__main__":
    raise SystemExit(entry())
