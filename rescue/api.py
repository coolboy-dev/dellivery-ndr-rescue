import logging
import os
import time
from contextlib import asynccontextmanager
from threading import Event, Thread
from uuid import UUID

import psycopg

from fastapi import FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from .fake import LocalFake
from .sandbox import Sandbox
from .service import Rescue
from .tms import Unavailable
from .web import mount


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: SecretStr


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def messages(texts):
    return {"messages": [{"text": text} for text in texts]}


def run_jobs(service, tenant, stop):
    next_cleanup = 0
    while not stop.wait(5):
        try:
            if isinstance(service.tms, Sandbox) and time.monotonic() >= next_cleanup:
                service.tms.expire()
                next_cleanup = time.monotonic() + 600
            service.recover_one()
            service.remind_one()
            if tenant:
                service.poll_once(tenant)
        except Unavailable:
            continue  # A failed page retains its checkpoint.
        except psycopg.Error:
            logging.warning("Database unavailable during TMS maintenance")


def create_app(service: Rescue | None = None):
    @asynccontextmanager
    async def lifespan(app):
        stop = Event()
        worker = Thread(target=run_jobs, args=(service, poll_tenant, stop), daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()

    enabled = os.getenv("EVAL_ENABLED", "").lower() == "true"
    demo = os.getenv("DEMO_ENABLED", "").lower() == "true"
    sandbox = os.getenv("TMS_MODE") == "sandbox"
    owner = os.getenv("TMS_API_KEY") if sandbox else None
    active = enabled or demo or bool(owner or os.getenv("OPS_TENANT"))
    app = FastAPI(lifespan=lifespan if active else None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def protect(request, call_next):
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.exception_handler(Unavailable)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "TMS temporarily unavailable"}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # FastAPI's default validation errors can echo an entire input object.
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    if not active:
        return app
    if service is None:
        dsn = os.environ["DATABASE_URL"]
        if sandbox:
            if demo:
                raise RuntimeError("The public demo picker is restricted to the local fake")
            for logger in ("httpx", "httpcore"):
                logging.getLogger(logger).setLevel(logging.WARNING)
            service = Rescue(dsn, Sandbox(dsn, os.environ["TMS_VAULT_KEY"], owner_key=owner))
        elif os.getenv("TMS_MODE") == "local-fake":
            service = Rescue(dsn, LocalFake(demo=demo))
        else:
            raise RuntimeError("Set TMS_MODE to sandbox or local-fake")
    if isinstance(service.tms, Sandbox):
        desk_tenant = service.tms.owner
        poll_tenant = desk_tenant if os.getenv("POLL_ENABLED", "").lower() == "true" else None
    else:
        desk_tenant = os.getenv("OPS_TENANT")
        poll_tenant = os.getenv("POLL_LOCAL_TENANT")
        if poll_tenant and poll_tenant not in LocalFake.tenants.values():
            raise RuntimeError("Unknown local poll tenant")
    @app.get("/healthz", include_in_schema=False)
    def readiness():
        # Probe the migrated schema without consuming TMS or model quota.
        try:
            # No startup options: Neon's pooled endpoint (PgBouncer) rejects them. Five
            # seconds lets a scaled-to-zero Neon compute wake before Render gives up.
            with psycopg.connect(service.dsn, connect_timeout=5) as db:
                db.execute("SET statement_timeout = 1500")
                db.execute("SELECT id FROM conversations LIMIT 0")
        except psycopg.Error:
            return Response(status_code=503)
        return Response(status_code=200)

    mount(app, service, demo, desk_tenant)
    if not enabled:
        return app

    @app.post("/api/eval/conversations")
    def start(body: Start):
        result = service.start(body.awb, body.tms_api_key)
        if result is None:
            raise HTTPException(404, "NDR unavailable")
        cid, texts = result
        return {"conversation_id": str(cid), **messages(texts)}

    @app.post("/api/eval/conversations/{id}/messages")
    def turn(id: UUID, body: Message):
        result = service.turn(id, body.text)
        if result is None:
            raise HTTPException(404, "Conversation unavailable")
        # An unverified write still answers 200: the reply claims nothing and the
        # case waits in the desk's review queue. A harness may treat 4xx as a crash.
        return messages(result.messages)

    return app
