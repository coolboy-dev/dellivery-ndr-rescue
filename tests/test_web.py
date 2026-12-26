import re
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from rescue.api import create_app
from rescue.understand import interpret
from rescue.web import quick_replies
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


MONDAY = date(2026, 12, 21)


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
def test_every_quick_reply_means_what_its_button_says(lang):
    def chips(reason, phase="collect"):
        case = {"stopped": False, "owned": False, "language": lang, "phase": phase, "reason": reason}
        return [text for _, text in quick_replies(case, MONDAY)]

    slots = chips("CUSTOMER_NOT_REACHABLE")
    assert len(slots) == 6  # Tue and Wed; Sunday is never offered
    for text in slots:
        kept, kind, day, slot, _ = interpret(text, lang, MONDAY)
        assert (kept, kind) == (lang, "reattempt") and day > MONDAY and slot
    assert interpret(chips("CUSTOMER_REFUSED")[0], lang, MONDAY)[:2] == (lang, "rto")
    assert interpret(chips("COD_NOT_READY")[0], lang, MONDAY)[:2] == (lang, "prepaid")
    assert chips("ADDRESS_ISSUE") == []
    yes, = chips("CUSTOMER_NOT_REACHABLE", "confirm")
    from rescue.understand import YES, normal
    assert normal(yes) in YES
    assert chips("CUSTOMER_NOT_REACHABLE", "booked") == []
    saturday = quick_replies({"stopped": False, "owned": False, "language": lang, "phase": "collect",
                              "reason": "CUSTOMER_NOT_REACHABLE"}, date(2026, 12, 26))
    assert "Sun" not in " ".join(label for label, _ in saturday)


def test_tapping_quick_replies_books_through_the_normal_flow(web):
    chat = demo(web)
    page = web.get(chat).text
    first = re.search(r'data-say="([^"]+)"', page)[1]
    assert send(web, chat, first).status_code == 200
    yes = re.search(r'data-say="([^"]+)"', web.get(chat).text)[1]
    assert send(web, chat, yes).status_code == 200
    page = web.get(chat).text
    assert "Re-attempt booked" in page and "data-say" not in page


def test_history_keeps_slot_dates_but_hides_numbers():
    from rescue.dialogue import safe_text
    case = {"reason": "CUSTOMER_NOT_REACHABLE", "kind": None}
    assert safe_text("2026-12-28 காலை", case) == "2026-12-28 காலை"
    assert safe_text("2026-12-28 morning, call 9876543210", case) == "[private details withheld]"
    assert safe_text("order 4521 tomorrow", case) == "order •••• tomorrow"
