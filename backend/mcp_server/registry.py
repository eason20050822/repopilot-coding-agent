"""FastMCP registration, strict input boundaries and bounded metadata-only audit."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from time import perf_counter
from typing import Annotated, Any

from anyio.to_thread import run_sync
from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import Tool, ToolAnnotations
from pydantic import Field, ValidationError

from .schema import MapResult, PatchResult, SearchResult, SourceSlice, Summary, Verification
from .session import Denied, Scratch

Revision = Annotated[int, Field(ge=0, strict=True)] | None
Line = Annotated[int, Field(ge=1, le=1_000_000, strict=True)]
_READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_PATCH = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
_TEST = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
_INVALID_ARGS = "Invalid type, range or missing argument."


class RepoServer(FastMCP):
    def __init__(self, case_id: str):
        super().__init__(
            "RepoPilot",
            instructions=(
                "One trusted local client per server. Changes persist in the disposable "
                "copy until shutdown. Review patches before testing. Use expected_revision "
                "to bind patches and tests to a previously read snapshot."
            ),
            host="127.0.0.1",
            streamable_http_path="/",
            stateless_http=True,
            json_response=True,
        )
        self.scratch = Scratch(case_id)
        self.recent: deque[dict] = deque(maxlen=100)
        self.audit_lock = Lock()

    def close(self) -> None:
        self.scratch.close()

    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema = {**tool.inputSchema, "additionalProperties": False}
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]):
        start = perf_counter()
        schemas = {tool.name: tool.inputSchema for tool in await self.list_tools()}
        status, message = "error", "Interrupted"
        try:
            if name not in schemas:
                raise Denied("Unknown tool.")
            # Check the wire values before FastMCP drops extra keys or parses
            # the string "null" as an omitted revision check.
            error = next(Draft202012Validator(schemas[name]).iter_errors(arguments), None)
            if error is not None:
                if error.validator == "additionalProperties":
                    raise Denied("Unexpected arguments. Use the published tool schema.")
                raise Denied(_INVALID_ARGS)
            result = await super().call_tool(name, arguments)
            status, message = "ok", "Completed"
            return result
        except Denied as exc:
            status, message = "blocked", str(exc)
            raise ToolError(message) from None
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, Denied):
                status, message = "blocked", str(cause)
            elif isinstance(cause, ValidationError):
                status, message = "blocked", _INVALID_ARGS
            else:
                status, message = "error", "Tool execution failed."
            raise ToolError(message) from None
        finally:
            with self.audit_lock:
                self.recent.append(
                    {
                        "time": datetime.now(timezone.utc).isoformat(),
                        "tool": name if name in schemas else "unknown",
                        "status": status,
                        "message": message,
                        "duration_ms": round((perf_counter() - start) * 1000),
                        "case_id": self.scratch.case.id,
                    }
                )


def build_mcp(case_id: str = "001") -> RepoServer:
    server = RepoServer(case_id)
    scratch = server.scratch

    @server.tool(annotations=_READ)
    async def get_repo_map(
        max_chars: Annotated[int, Field(ge=100, le=12_000, strict=True)] = 6000,
    ) -> MapResult:
        """List indexed Python files, symbol line ranges, imports and call edges."""
        return MapResult.model_validate(
            await run_sync(scratch.execute, scratch.repo_map, max_chars)
        )

    @server.tool(annotations=_READ)
    async def read_code_slice(
        path: Annotated[str, Field(min_length=1, max_length=256)],
        start: Line,
        end: Line,
    ) -> SourceSlice:
        """Read up to 200 lines from an indexed path. Both endpoints are 1-based, inclusive."""
        return SourceSlice.model_validate(
            await run_sync(scratch.execute, scratch.read, path, start, end)
        )

    @server.tool(annotations=_READ)
    async def search_symbol_refs(
        name: Annotated[str, Field(min_length=1, max_length=256)],
    ) -> SearchResult:
        """Find static references to a symbol id, qualified name or short name."""
        return SearchResult.model_validate(await run_sync(scratch.execute, scratch.refs, name))

    @server.tool(annotations=_PATCH)
    async def apply_unified_diff(
        diff: Annotated[str, Field(min_length=1, max_length=262144)],
        expected_revision: Revision = None,
    ) -> PatchResult:
        """Apply a reviewed Python diff to the copy, check syntax and rebuild the index."""
        return PatchResult.model_validate(
            await run_sync(scratch.execute, scratch.patch, diff, expected_revision)
        )

    @server.tool(annotations=_TEST)
    async def run_pytest_sandbox(
        timeout: Annotated[float, Field(ge=0.2, le=30, strict=True)] = 15,
        expected_revision: Revision = None,
    ) -> Verification:
        """Run real pytest in another temporary copy. Use only with trusted Python code."""
        return Verification.model_validate(
            await run_sync(scratch.execute, scratch.tests, timeout, expected_revision)
        )

    @server.tool(annotations=_READ)
    async def git_diff_summary() -> Summary:
        """Count net added and deleted lines per file against the original snapshot."""
        return Summary.model_validate(await run_sync(scratch.execute, scratch.summary))

    return server


async def tools_catalog(server: RepoServer) -> list[dict]:
    """Use exactly the same descriptions and JSON schemas as MCP tools/list."""
    return [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in await server.list_tools()
    ]


def audit_log(server: RepoServer) -> list[dict]:
    with server.audit_lock:
        return [entry.copy() for entry in server.recent]
