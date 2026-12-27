"""The same transition table drives LangGraph and the opt-in Python fallback."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from time import perf_counter
from typing import Any

from backend.benchmark.catalog import lookup
from backend.config import Settings
from backend.sandbox import Workspace

from . import nodes
from .nodes import Approval, Runtime, State
from .types import Event, Node, Report, RunRequest

# The second edge is a terminal status. Reflection alone can loop.
STEPS: dict[Node, tuple[Callable[[State, Runtime], State], Node]] = {
    "INDEX_REPO": (nodes.index_repo, "REPRODUCE_BUG"),
    "REPRODUCE_BUG": (nodes.reproduce_bug, "LOCALIZE"),
    "LOCALIZE": (nodes.localize, "PLAN_PATCH"),
    "PLAN_PATCH": (nodes.plan_patch, "GENERATE_DIFF"),
    "GENERATE_DIFF": (nodes.generate_diff, "HITL_APPROVAL"),
    "HITL_APPROVAL": (nodes.hitl_approval, "APPLY_AND_VERIFY"),
    "APPLY_AND_VERIFY": (nodes.apply_and_verify, "SELF_HEAL_REFLECT"),
    "SELF_HEAL_REFLECT": (nodes.self_heal_reflect, "LOCALIZE"),
    "FINAL_REPORT": (nodes.final_report, "FINAL_REPORT"),
}


def _invoke(state: State, *, name: Node, rt: Runtime) -> State:
    rt.node = name
    if name == "LOCALIZE":
        rt.number = len(state.get("attempts", [])) + 1
    if name != "FINAL_REPORT" and rt.cancelled():
        return {"status": "cancelled", "summary": "任务已取消。"}
    if name == "INDEX_REPO":
        # A second client may join at an approval before a final report exists.
        # Persist only the public execution choices, never the path or credentials.
        rt.log(
            name,
            "enter",
            execution={
                "runner": rt.runner,
                "engine": rt.engine,
                "version": rt.request.version,
                "strategy": rt.request.strategy,
                "hitl": rt.request.hitl,
            },
        )
    else:
        rt.log(name, "enter")
    if name == "FINAL_REPORT" and rt.cancelled():
        # The service seals cancellation on this enter event, under the same
        # lock as cancel(). A passing verification is provisional until then.
        state = {**state, "status": "cancelled", "summary": "任务已取消。"}
        if rt.provisional is not None:
            rt.provisional.rollback()
            rt.provisional = None
            previous = state["attempts"]
            last = previous[-1].model_copy(update={"passed": False, "rolled_back": True})
            state["attempts"] = [*previous[:-1], last]
            state["summary"] = "任务已取消，已回滚验证中的补丁。"
            rt.log(state["summary"], rolled_back=True, regressions=last.regressions)
    return STEPS[name][0](state, rt)


def _route(state: State, *, name: Node) -> Node:
    if name == "PLAN_PATCH" and state.get("refetch") and not state.get("status"):
        return "LOCALIZE"
    return "FINAL_REPORT" if state.get("status") else STEPS[name][1]


def _python(rt: Runtime) -> Report:
    state: State = {}
    name: Node = "INDEX_REPO"
    for _ in range(10 + 7 * rt.limit):
        state.update(_invoke(state, name=name, rt=rt))
        if name == "FINAL_REPORT":
            return state["report"]
        name = _route(state, name=name)
    raise RuntimeError("Unreachable state: exceeded transition budget")


def _langgraph(rt: Runtime, graph: Any) -> Report:
    builder = graph.StateGraph(State)
    builder.add_edge(graph.START, "INDEX_REPO")
    for name, (_, following) in STEPS.items():
        builder.add_node(name, partial(_invoke, name=name, rt=rt))
        if name == "FINAL_REPORT":
            builder.add_edge(name, graph.END)
        else:
            destinations = [following, "FINAL_REPORT"]
            if name == "PLAN_PATCH":
                destinations.append("LOCALIZE")
            builder.add_conditional_edges(name, partial(_route, name=name), destinations)
    app = builder.compile()
    result = app.invoke({"attempts": []}, {"recursion_limit": 10 + 7 * rt.limit})
    return result["report"]


def run_repair(
    request: RunRequest,
    *,
    settings: Settings | None = None,
    emit: Callable[[Event], None] = lambda event: None,
    approve: Approval | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> Report:
    settings = settings or Settings.read()
    if request.case_id:
        case, source = lookup(request.case_id)
        issue = request.issue or case.issue
    else:
        source = settings.resolve_trusted(request.path or "")
        issue = request.issue
    remote = request.engine == "remote" or request.engine == "auto" and bool(settings.api_key)
    if remote:
        settings.check_endpoint()
    graph = None
    if request.runner != "python":
        try:
            from langgraph import graph
        except ImportError:
            if request.runner == "langgraph":
                raise
    with Workspace(source) as workspace:
        rt = Runtime(
            request,
            issue,
            workspace,
            settings,
            "langgraph" if graph else "python",
            "remote" if remote else "local",
            emit,
            approve,
            cancelled,
            perf_counter(),
        )
        # Do not silently repeat a run if a graph node, model call or test fails.
        return _langgraph(rt, graph) if graph else _python(rt)
