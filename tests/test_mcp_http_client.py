"""Exercise the mounted MCP endpoint with the Python SDK on a real TCP socket."""

import asyncio
import socket
from contextlib import asynccontextmanager

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client import streamable_http

from backend.api import create_app
from backend.config import Settings
from backend.sandbox.patch import make_diff


@asynccontextmanager
async def serve(settings):
    config = uvicorn.Config(
        create_app(settings),
        log_config=None,
        access_log=False,
        ws="none",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        worker = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                assert not worker.done()
                await asyncio.sleep(0.01)
            async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=20) as http:
                yield http
        finally:
            server.should_exit = True
            await asyncio.wait_for(worker, timeout=15)


def transport(http):
    endpoint = str(http.base_url.join("/mcp/"))
    if hasattr(streamable_http, "streamable_http_client"):
        return streamable_http.streamable_http_client(endpoint, http_client=http)
    # Older supported 1.x clients create their own HTTPX transport.
    return streamable_http.streamablehttp_client(
        endpoint, httpx_client_factory=lambda **kw: httpx.AsyncClient(trust_env=False, **kw)
    )


async def repair(settings):
    async with serve(settings) as http:
        async with transport(http) as (read, write, _), ClientSession(read, write) as client:
            hello = await client.initialize()
            assert hello.serverInfo.name == "RepoPilot"
            tools = (await client.list_tools()).tools
            assert len(tools) == 6 and all(tool.outputSchema for tool in tools)

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                assert not result.isError, result.content
                assert result.structuredContent["case_id"] == "021"
                return result.structuredContent

            source = await call("read_code_slice", path="platform_slots.py", start=1, end=200)
            before = source["code"]
            after = before.replace("instant > self.end", "instant >= self.end")
            diff = make_diff(source["path"], before, after)
            edited = await call(
                "apply_unified_diff", diff=diff, expected_revision=source["revision"]
            )
            assert edited["applied"] and edited["revision"] == 1
            stale = await client.call_tool(
                "run_pytest_sandbox", {"expected_revision": source["revision"]}
            )
            assert stale.isError and "Stale revision" in stale.content[0].text
            verified = await call("run_pytest_sandbox", expected_revision=edited["revision"])
            assert verified["returncode"] == 0 and verified["passed"] and not verified["failed"]

        inspector = (await http.get("/api/tools")).raise_for_status().json()
        assert inspector["suggestions"]["revision"] == 1
        assert [(row["tool"], row["status"]) for row in inspector["audit"]] == [
            ("read_code_slice", "ok"),
            ("apply_unified_diff", "ok"),
            ("run_pytest_sandbox", "blocked"),
            ("run_pytest_sandbox", "ok"),
        ]
        assert (await http.get("/api/runs")).raise_for_status().json() == []


def test_sdk_streamable_http_repair_and_audit(tmp_path):
    settings = Settings(database=tmp_path / "history.db", mcp_case="021")
    asyncio.run(asyncio.wait_for(repair(settings), timeout=40))
