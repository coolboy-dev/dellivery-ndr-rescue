import secrets
from unittest.mock import Mock

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from rescue.api import create_app


def test_deployment_flags_and_readiness(database, monkeypatch):
    password = secrets.token_hex(24)
    env = {
        "TMS_MODE": "sandbox", "EVAL_ENABLED": "true", "DEMO_ENABLED": "false",
        "POLL_ENABLED": "false", "TMS_VAULT_KEY": Fernet.generate_key().decode(),
        "TMS_API_KEY": "synthetic-tenant", "OPS_USER": "desk", "OPS_PASSWORD": password,
        "DATABASE_URL": database,
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    request = Mock(side_effect=AssertionError("Readiness must not call the TMS"))
    monkeypatch.setattr("rescue.sandbox.Sandbox.page", request)
    with TestClient(create_app()) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/").status_code == 200
        assert client.get("/ops").status_code == 401
        assert client.get("/ops", auth=("desk", password)).status_code == 200
        assert client.post("/demo/LOCAL-001").status_code == 404
        assert client.post("/api/eval/conversations", json={}).status_code == 422
        assert client.post("/api/eval/conversations/invalid/messages", json={}).status_code == 422
    request.assert_not_called()


def test_database_down_is_unready(client, service):
    service.dsn = "host=/nonexistent dbname=private_database"
    response = client.get("/healthz")
    assert response.status_code == 503 and response.content == b""
