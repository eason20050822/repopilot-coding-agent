"""Protocol integration through a mounted ASGI app and a separate stdio process."""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import LATEST_PROTOCOL_VERSION
from starlette.applications import Starlette
from starlette.testclient import TestClient

from backend.api import create_app
from backend.benchmark.catalog import catalog, lookup
from backend.config import Settings
from backend.mcp_server import audit_log, build_mcp, tools_catalog
from backend.sandbox.patch import make_diff

TOOLS = {
    "get_repo_map",
    "read_code_slice",
    "search_symbol_refs",
    "apply_unified_diff",
    "run_pytest_sandbox",
    "git_diff_summary",
}


@pytest.fixture
def mcp_http():
    server = build_mcp()

    @asynccontextmanager
    async def lifespan(_app):
        try:
            async with server.session_manager.run():
                yield
        finally:
            server.close()

    app = Starlette(lifespan=lifespan)
    app.mount("/mcp", server.streamable_http_app())
    with TestClient(
        app,
        base_url="http://127.0.0.1:8765",
        headers={"Accept": "application/json, text/event-stream"},
    ) as client:
        yield client, server


def rpc(client, method, params=None):
    response = client.post(
        "/mcp/",
        json={
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
            "id": 1,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["jsonrpc"] == "2.0" and body["id"] == 1
    return body["result"]


def call(client, tool, **kwargs):
    result = rpc(client, "tools/call", {"name": tool, "arguments": kwargs})
    assert not result.get("isError"), result
    return result["structuredContent"]


@pytest.mark.parametrize("case_id", catalog().keys())
def test_inspector_arguments_follow_the_configured_case(case_id, tmp_path):
    settings = Settings(database=tmp_path / "audit.db", mcp_case=case_id)
    with TestClient(
        create_app(settings),
        base_url="http://127.0.0.1:8765",
        headers={"Accept": "application/json, text/event-stream"},
    ) as client:
        inspector = client.get("/api/tools").json()
        seed = inspector["suggestions"]
        assert seed["case_id"] == inspector["case_id"] == case_id
        snippet = call(client, "read_code_slice", **seed["read_code_slice"])
        symbols = call(client, "search_symbol_refs", **seed["search_symbol_refs"])
        assert symbols["name"] in snippet["code"]
        assert symbols["case_id"] == snippet["case_id"] == case_id
        assert symbols["revision"] == snippet["revision"] == seed["revision"] == 0


def diff_for(replacement: str):
    source = lookup("001")[1] / "tariffs.py"
    before = source.read_text("utf-8")
    return make_diff(source.name, before, before.replace("weight < self.limit_grams", replacement))


def test_http_negotiation_catalog_and_repair(mcp_http):
    client, server = mcp_http
    hello = rpc(
        client,
        "initialize",
        {
            "protocolVersion": LATEST_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "integration", "version": "1"},
        },
    )
    assert hello["serverInfo"]["name"] == "RepoPilot"
    assert "tools" in hello["capabilities"]
    client.headers["MCP-Protocol-Version"] = hello["protocolVersion"]
    initialized = client.post(
        "/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}
    )
    assert initialized.status_code == 202
    tools = rpc(client, "tools/list")["tools"]
    assert {t["name"] for t in tools} == TOOLS
    assert all(t["inputSchema"]["additionalProperties"] is False for t in tools)
    assert all("revision" in t["outputSchema"]["required"] for t in tools)
    assert tools == asyncio.run(tools_catalog(server))

    mapping = call(client, "get_repo_map", max_chars=1000)
    assert "Offer.accepts" in mapping["repo_map"]
    assert mapping["revision"] == 0 and mapping["case_id"] == "001"
    refs = call(client, "search_symbol_refs", name="book_freight")
    assert any(ref["kind"] == "call" for ref in refs["refs"])
    code = call(client, "read_code_slice", path="tariffs.py", start=11, end=14)
    assert "weight < self.limit_grams" in code["code"]
    baseline = call(client, "run_pytest_sandbox", expected_revision=0)
    assert baseline["returncode"] == 1 and baseline["failed"] and baseline["passed"]

    diff = diff_for("weight <= self.limit_grams")
    patch = call(client, "apply_unified_diff", diff=diff, expected_revision=0)
    assert patch["applied"] and patch["revision"] == 1
    summary = call(client, "git_diff_summary")
    assert summary["files"] == [{"path": "tariffs.py", "added": 1, "removed": 1}]
    after = call(client, "run_pytest_sandbox", expected_revision=1)
    assert after["returncode"] == 0 and not after["failed"]
    assert set(after["passed"]) == set(baseline["passed"] + baseline["failed"])
    assert "weight < self.limit_grams" in (lookup("001")[1] / "tariffs.py").read_text("utf-8")

    stale = rpc(
        client,
        "tools/call",
        {
            "name": "run_pytest_sandbox",
            "arguments": {
                "expected_revision": 0,
            },
        },
    )
    assert stale["isError"] and "Stale revision" in stale["content"][0]["text"]
    events = audit_log(server)
    assert events[-1]["status"] == "blocked"
    assert all(row["status"] == "ok" for row in events[:-1])
    assert "weight" not in json.dumps(events)


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("read_code_slice", {"path": "../.env", "start": 1, "end": 3}),
        ("read_code_slice", {"path": "C:\\private.py", "start": 1, "end": 3}),
        ("read_code_slice", {"path": "tariffs.py", "start": 1, "end": 201}),
        ("read_code_slice", {"path": "tariffs.py", "start": 3, "end": 2}),
        ("read_code_slice", {"path": "tariffs.py", "start": 0, "end": 2}),
        ("read_code_slice", {"path": "tariffs.py", "start": True, "end": 2}),
        ("read_code_slice", {"path": "tariffs.py", "start": 1}),
        ("run_pytest_sandbox", {"command": ["sh", "-c", "unexpected"]}),
        ("run_pytest_sandbox", {"timeout": 31}),
        ("run_pytest_sandbox", {"timeout": "5"}),
        ("run_pytest_sandbox", {"timeout": False}),
        ("run_pytest_sandbox", {"expected_revision": -1}),
        ("search_symbol_refs", {"name": ""}),
        ("get_repo_map", {"root": "untrusted"}),
        ("git_diff_summary", {"cwd": "outside"}),
        ("apply_unified_diff", {"diff": "--- a/../outside.py\n+++ b/../outside.py\n"}),
        ("apply_unified_diff", {"diff": "--- a/test_freight.py\n+++ b/test_freight.py\n"}),
        ("bogus", {"token": "private"}),
    ],
)
def test_blocked_inputs(mcp_http, name, args):
    client, server = mcp_http
    result = rpc(client, "tools/call", {"name": name, "arguments": args})
    assert result["isError"]
    assert audit_log(server)[-1]["status"] == "blocked"
    assert "private" not in json.dumps(audit_log(server))


def test_http_revision_distinguishes_json_null_from_string(mcp_http):
    client, server = mcp_http
    diff = diff_for("weight <= self.limit_grams")
    for name, args in (("apply_unified_diff", {"diff": diff}), ("run_pytest_sandbox", {})):
        result = rpc(
            client,
            "tools/call",
            {"name": name, "arguments": {**args, "expected_revision": "null"}},
        )
        assert result["isError"]
        assert audit_log(server)[-1]["status"] == "blocked"
    assert call(client, "git_diff_summary")["revision"] == 0
    assert call(client, "apply_unified_diff", diff=diff, expected_revision=None)["revision"] == 1
    assert call(client, "run_pytest_sandbox", expected_revision=None)["returncode"] == 0


def test_syntax_error_rolls_back(mcp_http):
    client, _ = mcp_http
    result = rpc(
        client,
        "tools/call",
        {
            "name": "apply_unified_diff",
            "arguments": {"diff": diff_for("weight <")},
        },
    )
    assert result["isError"] and "rolled back" in result["content"][0]["text"]
    summary = call(client, "git_diff_summary")
    assert not summary["files"] and summary["revision"] == 0


def test_transport_rejects_foreign_origins_and_hosts(mcp_http):
    client, _ = mcp_http
    assert (
        client.post("/mcp/", json={}, headers={"Origin": "https://remote.invalid"}).status_code
        == 403
    )
    assert client.post("/mcp/", json={}, headers={"Host": "remote.invalid"}).status_code == 421


def test_isolated_servers_competing_edits_and_close():
    async def run():
        left, right = build_mcp(), build_mcp()
        try:
            args = {"diff": diff_for("weight <= self.limit_grams"), "expected_revision": 0}
            edits = await asyncio.gather(
                *(left.call_tool("apply_unified_diff", args) for _ in range(2)),
                return_exceptions=True,
            )
            assert sum(isinstance(edit, ToolError) for edit in edits) == 1
            assert (await left.call_tool("git_diff_summary", {}))[1]["revision"] == 1
            assert (await right.call_tool("git_diff_summary", {}))[1]["revision"] == 0
            tree = left.scratch.workspace.root
            assert tree != right.scratch.workspace.root
        finally:
            left.close()
            right.close()
        assert not tree.exists()
        with pytest.raises(ToolError, match="Workspace closed"):
            await left.call_tool("get_repo_map", {})

    asyncio.run(run())


def test_case_allowlist():
    with pytest.raises(ValueError, match="Unknown case"):
        build_mcp("../../")


def test_stdio_sdk_client():
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "backend.mcp_server", "--case", "002"],
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            assert {tool.name for tool in (await client.list_tools()).tools} == TOOLS
            result = await client.call_tool("get_repo_map", {"max_chars": 500})
            assert result.structuredContent["case_id"] == "002"
            assert len(result.structuredContent["repo_map"]) <= 500

    asyncio.run(asyncio.wait_for(run(), timeout=30))
