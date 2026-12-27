"""Loopback API, SSE resumption and a mounted MCP Streamable HTTP endpoint."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from .benchmark.catalog import available
from .config import Settings
from .graph.types import RunRequest
from .mcp_server import audit_log, build_mcp, tools_catalog
from .mcp_server.session import Denied
from .service import Busy, Service

_ORIGINS = {
    f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (5173, 4173, 8765)
}


class BodyLimit:
    """Bound the actual bytes before parsing, including streaming request bodies."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        chunks = bytearray()
        while True:
            item = await receive()
            if item["type"] == "http.disconnect":
                return
            block = item.get("body", b"")
            if len(chunks) + len(block) > 512 * 1024:
                return await JSONResponse({"detail": "Body exceeds 512 KiB"}, status_code=413)(
                    scope, receive, send
                )
            chunks.extend(block)
            if not item.get("more_body"):
                break
        delivered = False

        async def buffered():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(chunks), "more_body": False}

        return await self.app(scope, buffered, send)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=1, le=5, strict=True)
    approved: StrictBool


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.read()
    server = build_mcp(cfg.mcp_case)
    protocol = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = Service(cfg)
        try:
            async with server.session_manager.run():
                yield
        finally:
            await asyncio.to_thread(app.state.service.close)
            server.close()

    app = FastAPI(title="RepoPilot Agent", version="1.0", lifespan=lifespan)
    app.mount("/mcp", protocol)
    app.add_middleware(BodyLimit)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # Neither raw request values nor user-supplied field names belong in errors.
        return JSONResponse({"detail": "Invalid request parameters"}, status_code=422)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(_ORIGINS),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Last-Event-ID", "MCP-Protocol-Version"],
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in _ORIGINS:
            return JSONResponse({"detail": "Origin refused"}, status_code=403)
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or len(length) > 9 or int(length) > 512 * 1024:
            return JSONResponse({"detail": "Body exceeds 512 KiB"}, status_code=413)
        return await call_next(request)

    @app.get("/api/health")
    def health():
        return {
            "remote_configured": bool(cfg.api_key),
            "model": cfg.model,
            "version": app.version,
            "trusted_count": len(cfg.trusted),
        }

    @app.get("/api/cases")
    def cases():
        return [case for case, _ in available().values()]

    @app.get("/api/tools")
    async def tools():
        scratch = server.scratch
        try:
            suggestions = await asyncio.to_thread(scratch.execute, scratch.inspector_arguments)
        except Denied:
            # Metadata and the audit trail remain available during a long pytest run.
            suggestions = {}
        return {
            "tools": await tools_catalog(server),
            "audit": audit_log(server),
            "case_id": cfg.mcp_case,
            "suggestions": suggestions,
        }

    @app.post("/api/runs", status_code=202)
    def start(request: RunRequest):
        try:
            uid = app.state.service.submit(request)
        except Busy as exc:
            raise HTTPException(429, str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(
                400, str(exc) if isinstance(exc, ValueError) else "Invalid path"
            ) from exc
        return {"id": uid}

    @app.get("/api/runs")
    def list_runs(limit: Annotated[int, Query(ge=1, le=100)] = 30):
        return app.state.service.history.recent(limit)

    @app.get("/api/runs/{uid}")
    def details(uid: str):
        row = app.state.service.history.get(uid)
        if not row:
            raise HTTPException(404, "Unknown run")
        return row

    @app.get("/api/runs/{uid}/events")
    async def events(
        uid: str,
        request: Request,
        after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
        last_event_id: Annotated[int | None, Header(ge=0, le=2**63 - 1)] = None,
    ):
        history = app.state.service.history
        if not await asyncio.to_thread(history.get, uid):
            raise HTTPException(404, "Unknown run")

        async def stream():
            cursor = max(after, last_event_id or 0)
            idle = 0
            while not await request.is_disconnected():
                status, rows = await asyncio.to_thread(history.read, uid, cursor)
                for seq, payload in rows:
                    yield f"id: {seq}\ndata: {payload}\n\n"
                    cursor = seq
                if status not in {"running", "waiting"}:
                    yield "event: done\ndata: " + json.dumps({"status": status}) + "\n\n"
                    break
                idle = 0 if rows else idle + 1
                if idle == 100:
                    yield ": keepalive\n\n"
                    idle = 0
                await asyncio.sleep(0.1)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/runs/{uid}/decision")
    def decide(uid: str, body: Decision):
        if not app.state.service.respond(uid, body.attempt, body.approved):
            raise HTTPException(409, "This attempt is not awaiting approval")
        return {"accepted": True}

    @app.post("/api/runs/{uid}/cancel")
    def cancel(uid: str):
        if not app.state.service.cancel(uid):
            raise HTTPException(409, "Run is no longer active")
        return {"accepted": True}

    return app
