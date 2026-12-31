"""Per-test production traces. No arbitrary repr, descriptor calls or frame retention."""

from __future__ import annotations

import dis
import inspect
import re
import sys
import types
from itertools import islice
from pathlib import Path

import pytest

MAX_EVENTS = 2048
MAX_CALLS = 32
MAX_PER_SYMBOL = 6
MAX_PATH = 72
MAX_CHANGES = 14
MAX_NAMES = 8
MAX_VALUE = 84

_PRIVATE = re.compile(
    r"pass(?:word|wd|phrase)|secret|credential|private.?key|api.?key|access.?key|"
    r"authorization|auth.?token|bearer|cookie|(?:^|_)token(?:$|_)",
    re.I,
)
_REDACT = re.compile(
    r"(?:[a-z]:[\\/]|/(?:users|home|tmp|var|root|opt)/|bearer\s+|"
    r"-----begin |(?:sk|ghp|gho|github_pat)[-_][\w-]{9}|[\w.+-]+@[\w.-]+\.\w+|"
    r"(?:token|secret|password|api.key)\s*[:=]|https?://)",
    re.I,
)


def short(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def _simple_object(value, depth: int, hidden: frozenset[int]) -> str:
    cls = type(value)
    if type(cls) is not type:
        return "<object>"
    name = type.__getattribute__(cls, "__name__")
    if not name.isidentifier() or len(name) > 48:
        return "<object>"
    if depth >= 2:
        return f"<{name}>"
    # Do not use vars, dir, getattr, repr or arbitrary user-defined descriptors.
    members = type.__getattribute__(cls, "__dict__")
    storage = members.get("__dict__")
    pairs = []
    if type(storage) is types.GetSetDescriptorType and storage.__objclass__ is cls:
        fields = storage.__get__(value, cls)
        if type(fields) is dict:
            pairs = list(islice(fields.items(), 4))
    else:
        for key, entry in islice(members.items(), 24):
            if type(entry) is types.MemberDescriptorType and entry.__objclass__ is cls:
                try:
                    pairs.append((key, entry.__get__(value, cls)))
                except (AttributeError, TypeError):
                    continue
                if len(pairs) >= 4:
                    break
    hidden |= _sensitive(pairs)
    parts = [
        f"{key}={preview(x, key, depth + 1, hidden)}"
        for key, x in pairs
        if type(key) is str and key.isidentifier() and not key.startswith("__") and len(key) <= 32
    ]
    return f"{name}({', '.join(parts)})" if parts else f"<{name}>"


def preview(value, name: str = "", depth: int = 0, hidden: frozenset[int] = frozenset()) -> str:
    """Display only bounded built-in data, never user code or addresses."""
    if id(value) in hidden or len(name) > 128 or _PRIVATE.search(name):
        return "<redacted>"
    typ = type(value)
    if value is None or typ is bool or typ is float:
        return repr(value)
    if typ is int:
        return str(value) if value.bit_length() <= 160 else "<large int>"
    if typ is str:
        if len(value) > 256 or _REDACT.search(value):
            return "<redacted>"
        return short(repr(value), MAX_VALUE)
    if typ is bytes or typ is bytearray:
        return f"<{len(value)} bytes>"
    if typ is set or typ is frozenset:
        return f"<set {len(value)}>"
    if depth >= 2:
        return "…"
    if typ is list or typ is tuple:
        parts = [preview(v, "", depth + 1, hidden) for v in value[:4]]
        if len(value) > 4:
            parts.append("…")
        mid = ", ".join(parts)
        if typ is tuple and len(value) == 1:
            mid += ","
        result = "[" + mid + "]" if typ is list else "(" + mid + ")"
    elif typ is dict:
        pairs = list(islice(value.items(), 4))
        hidden |= _sensitive(pairs)
        parts = [
            preview(k, "", depth + 1, hidden)
            + ": "
            + preview(v, k if type(k) is str else "", depth + 1, hidden)
            for k, v in pairs
        ]
        if len(value) > 4:
            parts.append("…")
        result = "{" + ", ".join(parts) + "}"
    else:
        result = _simple_object(value, depth, hidden)
    return short(result, MAX_VALUE)


def _safe(value, name: str, hidden: frozenset[int]) -> str:
    try:
        return preview(value, name, hidden=hidden)
    except Exception:
        return "<unavailable>"


def _sensitive(pairs) -> frozenset[int]:
    return frozenset(
        id(value)
        for key, value in pairs
        if type(key) is str and (len(key) > 128 or _PRIVATE.search(key)) and value is not None
    )


def _hidden(local) -> frozenset[int]:
    return _sensitive(local.items())


def _values(frame, inputs=False) -> dict[str, str]:
    code, local = frame.f_code, frame.f_locals
    n = code.co_argcount + code.co_kwonlyargcount
    n += int(bool(code.co_flags & 0x04)) + int(bool(code.co_flags & 0x08))
    names = (
        code.co_varnames[:n] if inputs else code.co_varnames + code.co_freevars + code.co_cellvars
    )
    values, hidden = {}, _hidden(local)
    for name in names:
        if len(values) == MAX_NAMES:
            break
        if name not in local or name.startswith("__") or len(name) > 64:
            continue
        values[name] = _safe(local[name], name, hidden)
    return values


class ExecutionTraceDelta:
    """A pytest plugin installed only in the instrumented child, during the call phase."""

    def __init__(self, root: Path, functions: dict, budget: int = MAX_EVENTS):
        if type(budget) is not int or not 1 <= budget <= MAX_EVENTS:
            raise ValueError("Invalid per-test budget")
        self.budget = budget
        self.targets = {
            (str(root / f["path"]), f["first"], f["name"]): key for key, f in functions.items()
        }
        self.paths = {key[0] for key in self.targets}
        self.records: dict[str, dict] = {}
        self.active: dict[int, tuple[str, dict | None, dict]] = {}

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item):
        previous = sys.gettrace()
        self.active.clear()
        self.call_count = 0
        if previous is not None or len(self.records) >= 128:
            raise RuntimeError("Unexpected trace hook or excessive number of tests")
        self.current = {"events": 0, "limited": False, "dropped": False, "functions": {}}
        self.records[item.nodeid] = self.current
        sys.settrace(self.enter)
        try:
            yield
        finally:
            sys.settrace(previous)
            self.active.clear()

    def _step(self):
        if self.current["events"] >= self.budget:
            self.current["limited"] = True
            sys.settrace(None)  # The native suite guard and the process deadline remain active.
            return False
        self.current["events"] += 1
        return True

    def enter(self, frame, event, arg):
        code = frame.f_code
        if event != "call" or code.co_filename not in self.paths or not self._step():
            return None
        key = self.targets.get((code.co_filename, code.co_firstlineno, code.co_name))
        if not key:
            return self._count_only
        fid = id(frame)
        if fid in self.active and self.active[fid][0] == key:
            return self.visit  # resumed generator or coroutine
        row = self.current["functions"].setdefault(key, {"count": 0, "lines": [], "calls": []})
        row["count"] += 1
        if len(row["calls"]) >= MAX_PER_SYMBOL or self.call_count >= MAX_CALLS:
            self.current["dropped"] = True
            self.active[fid] = (key, None, {})
        else:
            self.call_count += 1
            inputs = _values(frame, True)
            call = {
                "args": inputs,
                "path": [],
                "changes": [],
                "locals": {},
                "yields": [],
                "exit": "incomplete",
                "return": None,
                "truncated": False,
            }
            row["calls"].append(call)
            self.active[fid] = (key, call, dict(inputs))
        return self.visit

    def _count_only(self, frame, event, arg):
        return self._count_only if self._step() else None

    def visit(self, frame, event, arg):
        if not self._step():
            return None
        record = self.active.get(id(frame))
        if record is None:
            return None
        key, call, previous = record
        if event == "line":
            lines = self.current["functions"][key]["lines"]
            if frame.f_lineno not in lines:
                lines.append(frame.f_lineno)
            if call is not None and len(call["path"]) < MAX_PATH:
                call["path"].append(frame.f_lineno)
                if len(call["changes"]) < MAX_CHANGES:
                    values = _values(frame)
                    changed = {k: v for k, v in values.items() if previous.get(k) != v}
                    changed.update({k: "<unset>" for k in previous if k not in values})
                    if changed:
                        call["changes"].append([len(call["path"]) - 1, changed])
                    previous.clear()
                    previous.update(values)
                else:
                    call["changes_capped"] = True
            elif call is not None:
                call["truncated"] = True
        elif event == "return":
            op = dis.opname[frame.f_code.co_code[frame.f_lasti]] if frame.f_lasti >= 0 else ""
            # CPython 3.10 backs up one word on suspension at YIELD_FROM.
            following = frame.f_lasti + 2
            delegated = (
                sys.version_info < (3, 11)
                and following < len(frame.f_code.co_code)
                and dis.opname[frame.f_code.co_code[following]] == "YIELD_FROM"
            )
            yielded = op.startswith("YIELD") or delegated
            if call is not None:
                call["locals"] = _values(frame)
                if yielded:
                    call["exit"] = "suspended"
                    coroutine = frame.f_code.co_flags & (
                        inspect.CO_COROUTINE | inspect.CO_ITERABLE_COROUTINE
                    )
                    if not coroutine and len(call["yields"]) < 4:
                        call["yields"].append(_safe(arg, "", _hidden(frame.f_locals)))
                elif op.startswith("RETURN"):
                    call.update(
                        exit="return", **{"return": _safe(arg, "", _hidden(frame.f_locals))}
                    )
                else:
                    call["exit"] = "raised"
            if not yielded:
                self.active.pop(id(frame), None)
        return self.visit
