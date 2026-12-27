"""Typed structuredContent contracts published as MCP outputSchema."""

from pydantic import BaseModel, ConfigDict

from backend.indexer.analysis import RefKind


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    revision: int


class MapResult(Snapshot):
    repo_map: str
    files: list[str]


class SourceSlice(Snapshot):
    path: str
    start: int
    end: int
    code: str


class Reference(BaseModel):
    path: str
    line: int
    column: int
    kind: RefKind
    symbol: str


class SearchResult(Snapshot):
    name: str
    refs: list[Reference]
    total: int


class PatchResult(Snapshot):
    applied: bool
    paths: list[str]


class Verification(Snapshot):
    returncode: int
    output: str
    timed_out: bool
    passed: list[str]
    failed: list[str]
    skipped: list[str]
    duration_ms: int


class Change(BaseModel):
    path: str
    added: int
    removed: int


class Summary(Snapshot):
    files: list[Change]
    added: int
    removed: int
