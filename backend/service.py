"""A bounded worker pool; approval waits on a per-attempt condition, never on the event loop."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Condition, Lock
from time import perf_counter
from uuid import uuid4

from .benchmark.catalog import lookup
from .config import Settings
from .graph.runner import run_repair
from .graph.types import Event, Report, RunRequest
from .history import History

log = logging.getLogger(__name__)


class Busy(RuntimeError):
    pass


@dataclass
class Control:
    changed: Condition = field(default_factory=Condition)
    waiting: int | None = None
    accepted: bool | None = None
    stopped: bool = False
    sealed: bool = False
    seq: int = 0


class Service:
    def __init__(self, settings: Settings, *, capacity: int = 3, approval_timeout: float = 600):
        self.settings = settings
        self.history = History(settings.database)
        self.history.recover()
        self.capacity = capacity
        self.approval_timeout = approval_timeout
        self.pool = ThreadPoolExecutor(max_workers=capacity, thread_name_prefix="repair")
        self.lock = Lock()
        self.active: dict[str, Control] = {}
        self.closing = False

    def submit(self, request: RunRequest) -> str:
        if request.case_id:
            case, _ = lookup(request.case_id)
            title = case.title
        else:
            self.settings.resolve_trusted(request.path or "")
            title = request.issue[:100]
        if request.engine == "remote":
            self.settings.check_endpoint()
        uid, ctl = uuid4().hex, Control()
        with self.lock:
            if self.closing:
                raise Busy("服务正在关闭。")
            if len(self.active) >= self.capacity:
                raise Busy("有任务正在运行或等待审批，请稍后重试。")
            self.history.create(uid, title, request.case_id)
            self.active[uid] = ctl
            self.pool.submit(self._work, uid, request, ctl)
        return uid

    def _work(self, uid: str, request: RunRequest, ctl: Control) -> None:
        started = perf_counter()
        pending: list[Event] = []
        pending_bytes = 0
        flushed_ms: int | None = None

        def flush_lines() -> None:
            nonlocal pending_bytes, flushed_ms
            if pending:
                self.history.record_lines(uid, pending)
                flushed_ms = pending[-1].elapsed_ms
                pending.clear()
                pending_bytes = 0

        def emit(event: Event) -> None:
            nonlocal pending_bytes, flushed_ms
            with ctl.changed:
                # Publish the first line immediately. During a burst, check the
                # elapsed time on arrival rather than running per-job timers.
                if event.kind == "line" and not event.data:
                    pending.append(event)
                    pending_bytes += len(event.message.encode("utf-8"))
                    ctl.seq = event.seq
                    if (
                        flushed_ms is None
                        or event.elapsed_ms - flushed_ms >= 80
                        or len(pending) >= 32
                        or pending_bytes >= 32 * 1024
                    ):
                        flush_lines()
                    return
                # A status change, patch or final report must never overtake logs.
                flush_lines()
                flushed_ms = None
                if event.node == "FINAL_REPORT":
                    ctl.sealed = True
                if event.kind == "approval":
                    ctl.waiting, ctl.accepted = event.attempt, None
                self.history.record(uid, event)
                ctl.seq = event.seq
                if event.data.get("approved") and not request.hitl:
                    self.history.decision(uid, event.attempt, "auto")

        def approve(number: int, diff: str) -> bool:
            with ctl.changed:
                answered = ctl.changed.wait_for(
                    lambda: ctl.accepted is not None or ctl.stopped, self.approval_timeout
                )
                choice = (
                    "timeout"
                    if not answered
                    else "cancelled"
                    if ctl.stopped
                    else "approved"
                    if ctl.accepted
                    else "rejected"
                )
                self.history.decision(uid, number, choice)
                ctl.waiting = None
                return choice == "approved"

        try:
            run_repair(
                request,
                settings=self.settings,
                emit=emit,
                approve=approve,
                cancelled=lambda: ctl.stopped,
            )
        except Exception as exc:
            # No repr of credentials, remote response, paths or tracebacks in API errors.
            with ctl.changed:
                ctl.sealed = True
            log.error("Run %s failed with %s", uid, type(exc).__name__)
            message = f"{type(exc).__name__} · 运行中断，请检查项目结构及沙箱限制。"
            if ctl.stopped:
                message = "任务已取消。"
            report = Report(
                status="cancelled" if ctl.stopped else "error",
                summary=message,
                engine=request.engine,
                runner=request.runner,
                strategy=request.strategy,
                version=request.version,
                baseline_passed=[],
                baseline_failed=[],
                attempts=[],
                full_tokens=0,
                context_tokens=0,
                duration_ms=int(1000 * (perf_counter() - started)),
            )
            emit(
                Event(
                    seq=ctl.seq + 1,
                    node="FINAL_REPORT",
                    kind="result",
                    attempt=0,
                    message=message,
                    elapsed_ms=report.duration_ms,
                    data={"report": report.model_dump()},
                )
            )
        finally:
            with self.lock:
                self.active.pop(uid, None)

    def respond(self, uid: str, attempt: int, approved: bool) -> bool:
        with self.lock:
            ctl = self.active.get(uid)
        if ctl is None:
            return False
        with ctl.changed:
            if ctl.sealed or ctl.stopped or ctl.waiting != attempt or ctl.accepted is not None:
                return False
            ctl.accepted = approved
            ctl.changed.notify_all()
            return True

    def cancel(self, uid: str) -> bool:
        with self.lock:
            ctl = self.active.get(uid)
        if ctl is None:
            return False
        with ctl.changed:
            if ctl.sealed or ctl.stopped:
                return False
            ctl.stopped = True
            ctl.changed.notify_all()
        return True

    def cancel_all(self) -> None:
        """Begin shutdown before the ASGI server drains still-open SSE requests."""
        with self.lock:
            self.closing = True
            ids = list(self.active)
        for uid in ids:
            self.cancel(uid)

    def close(self) -> None:
        self.cancel_all()
        self.pool.shutdown(wait=True)
