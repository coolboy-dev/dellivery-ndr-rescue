import logging
import os
from contextlib import asynccontextmanager
from threading import Event, Thread
from uuid import UUID

import psycopg

from fastapi import FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from .fake import LocalFake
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
    while not stop.wait(5):
        try:
            service.recover_one()
            service.remind_one()
            if tenant:
                service.feed.page(tenant)
        except Unavailable:
            continue  # A failed page retains its checkpoint.
        except psycopg.Error:
            logging.warning("Database unavailable during TMS maintenance")


def create_app(service: Rescue | None = None):
    @asynccontextmanager
    async def lifespan(app):
        tenant = os.getenv("POLL_LOCAL_TENANT")
        if tenant and tenant not in LocalFake.tenants.values():
            raise RuntimeError("Unknown local poll tenant")
        stop = Event()
        worker = Thread(target=run_jobs, args=(service, tenant, stop), daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()

    enabled = os.getenv("EVAL_ENABLED", "").lower() == "true"
    demo = os.getenv("DEMO_ENABLED", "").lower() == "true"
    active = enabled or demo or bool(os.getenv("OPS_TENANT"))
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
        if os.getenv("TMS_MODE") != "local-fake":
            raise RuntimeError("Only the explicit local-fake TMS is available.")
        service = Rescue(os.environ["DATABASE_URL"], LocalFake(demo=demo))
    mount(app, service, demo)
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
    def turn(id: UUID, body: Message, response: Response):
        result = service.turn(id, body.text)
        if result is None:
            raise HTTPException(404, "Conversation unavailable")
        if result.needs_review:
            response.status_code = 409
        return messages(result.messages)

    return app
