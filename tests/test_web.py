from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from rescue.api import create_app
from rescue.ops import dashboard
from rescue.tms import Event

AUTH = ("operator", "only-a-test")
HEADERS = {"X-NDR": "browser"}


@pytest.fixture
def web(monkeypatch, service):
    monkeypatch.setenv("OPS_TENANT", "alpha")
    monkeypatch.setenv("OPS_USER", AUTH[0])
    monkeypatch.setenv("OPS_PASSWORD", AUTH[1])
    monkeypatch.setenv("DEMO_ENABLED", "true")
    monkeypatch.setenv("EVAL_ENABLED", "false")
    with TestClient(create_app(service)) as client:
        yield client


def demo(web):
    chat = web.post("/demo/LOCAL-001", headers=HEADERS).json()["chat_id"]
    return "/chat/" + chat


def send(web, path, text):
    return web.post(path, headers=HEADERS, json={"text": text})


def test_ops_boundaries_and_private_chat(web, service):
    assert web.get("/").status_code == 200
    assert web.get("/ops").status_code == 401
    assert web.get("/ops", auth=("operator", "wrong")).status_code == 401
    assert web.post("/api/eval/conversations", json={}).status_code == 404
    assert web.post("/demo/LOCAL-001").status_code == 403
    cid, _ = service.start("LOCAL-001", SecretStr("local-beta"))
    assert web.get(f"/chat/{cid}").status_code == 404
    assert web.get(f"/chat/{uuid4()}").status_code == 404
    assert "LOCAL-001" not in web.get("/ops", auth=AUTH).text
    assert web.post(f"/ops/{cid}/take", auth=AUTH, headers=HEADERS, json={}).status_code == 404
    assert web.post(f"/ops/{cid}/take", auth=AUTH, json={}).status_code == 403
    chat = demo(web)
    assert web.get(chat).headers["cache-control"] == "no-store"
    send(web, chat, "<script>alert('x')</script>")
    assert "<script>alert" not in web.get(chat).text
    assert "<script>alert" not in web.get("/ops", auth=AUTH).text


def test_takeover_suppresses_bot_and_reminder_and_invalidates_proposal(web, service):
    chat = demo(web)
    cid, _ = service.start("LOCAL-001", SecretStr("local-alpha"))
    path = f"/ops/{cid}/"

    def operator(action, text=""):
        return web.post(path + action, headers=HEADERS, auth=AUTH, json={"text": text})

    assert operator("take").status_code == 200
    with service.connect() as db:
        assert db.execute("SELECT remind_at FROM conversations").fetchone()["remind_at"] is None
    assert operator("release").status_code == 200
    send(web, chat, "tomorrow evening")
    assert operator("take").status_code == 200
    assert send(web, chat, "yes").status_code == 200
    assert not service.tms.actions
    assert operator("message", "We offer a discount").status_code == 422
    assert operator("message", "I can help with this").status_code == 200
    html = web.get(chat).text
    assert "I can help with this" in html and "Desk took over" not in html
    assert "Desk took over" in web.get("/ops?queue=desk", auth=AUTH).text
    assert operator("release").status_code == 200
    send(web, chat, "yes")
    assert not service.tms.actions
    assert operator("take").status_code == 200
    send(web, chat, "STOP")
    assert operator("message", "Please reply").status_code == 409
    assert "Messages stopped" in web.get(chat).text


def test_ops_counts_verified_rto_as_resolution_only(web, service):
    service.tms.events["alpha"].append(Event("r", "OTHER", "CUSTOMER_REFUSED"))
    cid, _ = service.start("OTHER", SecretStr("local-alpha"))
    service.turn(cid, "return it")
    service.turn(cid, "yes")
    chat = demo(web)
    send(web, chat, "tomorrow morning")
    send(web, chat, "yes")
    with service.connect() as db:
        metrics, cases = dashboard(db, "alpha", "oth", "CUSTOMER_REFUSED")
        assert metrics["contacted"] == metrics["resolved"] == 2
        assert metrics["booked"] == 1 and metrics["rate"] == "50.0%"
        assert metrics["seconds"] is not None
        assert [c["awb"] for c in cases] == ["OTHER"]
    assert "LOCAL-001" not in web.get("/ops?reason=CUSTOMER_REFUSED", auth=AUTH).text


def test_operator_keeps_selected_case_during_queue_transition(web, service):
    demo(web)
    cid, _ = service.start("LOCAL-001", SecretStr("local-alpha"))
    url = f"/ops?queue=active&case={cid}"
    assert "Take over" in web.get(url, auth=AUTH).text
    assert web.post(f"/ops/{cid}/take", auth=AUTH, headers=HEADERS, json={}).status_code == 200
    html = web.get(url, auth=AUTH).text
    assert "No cases match" in html and "Reply as delivery desk" in html


def test_failed_opt_out_can_only_be_read_back(web, service, monkeypatch):
    chat = demo(web)
    cid, _ = service.start("LOCAL-001", SecretStr("local-alpha"))
    monkeypatch.setattr(service.tms, "suppressed", lambda *args, **kwargs: False)
    assert send(web, chat, "STOP").json()["review"]
    assert "Recheck opt-out" in web.get("/ops", auth=AUTH).text
    monkeypatch.setattr(service.tms, "opt_out", lambda *a, **kw: pytest.fail("unsafe repeat"))
    monkeypatch.setattr(service.tms, "suppressed", lambda *args, **kwargs: True)
    assert web.post(f"/ops/{cid}/check-stop", auth=AUTH, headers=HEADERS, json={}).status_code == 200
    assert "Recheck opt-out" not in web.get("/ops", auth=AUTH).text
    assert "Messages stopped" in web.get(chat).text
