"""JSON boundaries for CLI, SSE, history and versioned replay."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Strategy = Literal["Baseline-SingleFile", "SingleShot-AST", "RepoPilot-Full"]
STRATEGIES: tuple[Strategy, ...] = ("Baseline-SingleFile", "SingleShot-AST", "RepoPilot-Full")
Version = Literal["v1", "v2", "v3"]
Status = Literal["passed", "failed", "rejected", "clean", "error", "cancelled"]
Node = Literal[
    "INDEX_REPO",
    "REPRODUCE_BUG",
    "LOCALIZE",
    "PLAN_PATCH",
    "GENERATE_DIFF",
    "HITL_APPROVAL",
    "APPLY_AND_VERIFY",
    "SELF_HEAL_REFLECT",
    "FINAL_REPORT",
]


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    case_id: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    path: str | None = Field(default=None, min_length=1, max_length=512)
    issue: str = Field(default="", max_length=2000)
    hitl: bool = False
    strategy: Strategy = "RepoPilot-Full"
    version: Version = "v3"
    engine: Literal["local", "remote", "auto"] = "local"
    runner: Literal["langgraph", "python", "auto"] = "auto"
    max_attempts: int = Field(default=3, ge=1, le=5)
    timeout: float = Field(default=15, ge=0.2, le=60)

    @model_validator(mode="after")
    def require_source(self) -> RunRequest:
        if bool(self.case_id) == bool(self.path):
            raise ValueError("Choose one case_id or trusted local path")
        if self.path and not self.issue:
            raise ValueError("An issue description is required for local repositories")
        return self


class Event(BaseModel):
    seq: int
    node: Node
    kind: Literal["enter", "info", "line", "approval", "result"]
    attempt: int
    message: str
    elapsed_ms: int
    data: dict[str, Any] = Field(default_factory=dict)


class Attempt(BaseModel):
    number: int
    target: str = ""
    rule: str = ""
    diff: str = ""
    syntax_ok: bool = False
    applied: bool = False
    rolled_back: bool = False
    passed: bool = False
    regressions: list[str] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
    detail: str = ""
    reflection: str = ""


class Report(BaseModel):
    status: Status
    summary: str
    strategy: Strategy
    version: Version
    runner: str
    engine: str
    baseline_passed: list[str]
    baseline_failed: list[str]
    attempts: list[Attempt]
    full_tokens: int
    context_tokens: int
    duration_ms: int
    diff: str = ""
    # Only set when Git needs different context bytes than the reviewed proposal.
    export_diff: str = Field(default="", exclude_if=lambda value: not value)
