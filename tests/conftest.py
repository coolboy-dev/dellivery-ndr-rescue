from datetime import date
from pathlib import Path

import pgserver
import psycopg
import pytest
from fastapi.testclient import TestClient

from rescue.api import create_app
from rescue.fake import LocalFake
from rescue.service import Rescue


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    server = pgserver.get_server(tmp_path_factory.mktemp("db"), cleanup_mode="delete")
    try:
        with psycopg.connect(server.get_uri()) as db:
            for migration in sorted(Path("migrations").glob("*.sql")):
                db.execute(migration.read_text())
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture
def service(database):
    service = Rescue(database, LocalFake(), clock=lambda: date(2026, 12, 21))
    with service.connect() as db:
        db.execute("TRUNCATE sandbox_credentials, suppressions, timeline, conversations, ndr_events, feed_progress, tms_budget")
    return service


@pytest.fixture
def client(service, monkeypatch):
    monkeypatch.delenv("POLL_LOCAL_TENANT", raising=False)
    monkeypatch.setenv("EVAL_ENABLED", "true")
    with TestClient(create_app(service)) as client:
        yield client


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    for name in ("TMS_MODE", "TMS_API_KEY", "TMS_VAULT_KEY", "POLL_ENABLED", "OPS_TENANT",
                 "OPS_USER", "OPS_PASSWORD", "DEMO_ENABLED", "POLL_LOCAL_TENANT",
                 "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "VOICE_TEST_TO", "PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("NDR_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
