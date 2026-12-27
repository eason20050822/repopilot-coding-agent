"""Record real read, patch, test and denied MCP calls for the static inspector."""

from __future__ import annotations

import asyncio
import json

from mcp.server.fastmcp.exceptions import ToolError

from backend.config import PROJECT
from backend.graph.runner import RunRequest, run_repair
from backend.mcp_server import audit_log, build_mcp, tools_catalog

from .run_swe_eval import _clean, write


async def export() -> dict:
    server = build_mcp("001")
    try:
        report = await asyncio.to_thread(run_repair, RunRequest(case_id="001", engine="local"))
        if not report.diff:
            raise ValueError("Example repair must pass before publishing")
        actions = [
            ("get_repo_map", {"max_chars": 2000}),
            ("read_code_slice", {"path": "tariffs.py", "start": 9, "end": 15}),
            ("search_symbol_refs", {"name": "cheapest"}),
            ("apply_unified_diff", {"diff": report.diff, "expected_revision": 0}),
            ("run_pytest_sandbox", {"timeout": 15, "expected_revision": 1}),
            ("git_diff_summary", {}),
            ("read_code_slice", {"path": "../private.py", "start": 1, "end": 2}),
            ("run_pytest_sandbox", {"command": "echo"}),
        ]
        examples = {}
        for i, (name, args) in enumerate(actions, 1):
            try:
                _, result = await server.call_tool(name, args)
            except ToolError:
                if i < 7:
                    raise
                continue
            if i >= 7:
                raise RuntimeError("Expected a rejected call")
            examples[name] = {
                "request": {
                    "jsonrpc": "2.0",
                    "id": i,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": args},
                },
                "result": result,
            }
        return _clean(
            {
                "case_id": "001",
                "tools": await tools_catalog(server),
                "audit": audit_log(server),
                "examples": examples,
            }
        )
    finally:
        server.close()


if __name__ == "__main__":
    payload = asyncio.run(export())
    write(
        PROJECT / "frontend/public/data/tools.json",
        json.dumps(payload, ensure_ascii=False, indent=2),
    )
