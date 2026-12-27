import base64
import hashlib
import hmac
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from rescue.api import create_app

AUTH = ("operator", "only-a-test")
HEADERS = {"X-NDR": "browser"}
BASE = "https://desk.example.test"
TOKEN = "twilio-test-token"


@pytest.fixture
def phone(monkeypatch, service):
    for name, value in {"OPS_TENANT": "alpha", "OPS_USER": AUTH[0], "OPS_PASSWORD": AUTH[1],
                        "DEMO_ENABLED": "true", "EVAL_ENABLED": "false",
                        "TWILIO_ACCOUNT_SID": "AC-test", "TWILIO_AUTH_TOKEN": TOKEN,
                        "TWILIO_FROM": "+15005550006", "VOICE_TEST_TO": "+910000000000",
                        "PUBLIC_URL": BASE}.items():
        monkeypatch.setenv(name, value)
    placed = []

    class Created:
        status_code = 201

    monkeypatch.setattr("rescue.voice.httpx.post", lambda url, **kw: placed.append(kw) or Created())
    with TestClient(create_app(service)) as client:
        client.placed = placed
        yield client


def press(client, chat, digits=None, sign=True):
    fields = {"CallSid": "CA1"} | ({"Digits": digits} if digits else {})
    data = BASE + f"/voice/{chat}" + "".join(k + v for k, v in sorted(fields.items()))
    signature = base64.b64encode(hmac.new(TOKEN.encode(), data.encode(), hashlib.sha1).digest()).decode()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if sign:
        headers["X-Twilio-Signature"] = signature
    return client.post(f"/voice/{chat}", content=urlencode(fields), headers=headers)


def case(service):
    with service.connect() as db:
        return db.execute("SELECT id, chat_id, phase, stopped FROM conversations").fetchone()


def test_keypad_call_books_through_the_same_rules(phone, service):
    phone.post("/demo/LOCAL-001", headers=HEADERS)
    c = case(service)
    assert phone.post(f"/ops/{c['id']}/call", auth=AUTH, json={}).status_code == 403
    assert phone.post(f"/ops/{c['id']}/call", headers=HEADERS, auth=AUTH, json={}).status_code == 200
    assert phone.placed[0]["data"]["To"] == "+910000000000"
    assert phone.placed[0]["data"]["Url"] == f"{BASE}/voice/{c['chat_id']}"
    assert "Call customer" in phone.get(f"/ops?case={c['id']}", auth=AUTH).text

    assert press(phone, c["chat_id"], sign=False).status_code == 403
    menu = press(phone, c["chat_id"]).text
    assert "<Gather" in menu and "Press 1 for" in menu and "Press 0 to stop" in menu
    assert "Re-attempt on" in press(phone, c["chat_id"], "1").text  # first slot chip
    assert "Press 1 for Yes" in press(phone, c["chat_id"]).text  # redial resumes the proposal
    assert not service.tms.actions
    booked = press(phone, c["chat_id"], "1").text
    assert "Re-attempt booked" in booked and "<Gather" not in booked
    assert len(service.tms.actions) == 1 and case(service)["phase"] == "booked"
    assert phone.post(f"/ops/{c['id']}/call", headers=HEADERS, auth=AUTH, json={}).status_code == 409
    assert "Placed a voice call" in phone.get(f"/ops?case={c['id']}", auth=AUTH).text


def test_zero_stops_and_bad_keys_change_nothing(phone, service):
    phone.post("/demo/LOCAL-001", headers=HEADERS)
    c = case(service)
    assert "<Gather" in press(phone, c["chat_id"], "9").text
    assert case(service)["phase"] == "collect"
    stopped = press(phone, c["chat_id"], "0").text
    assert "any more messages" in stopped and "<Gather" not in stopped
    assert case(service)["stopped"] and not service.tms.actions
    assert phone.post(f"/ops/{c['id']}/call", headers=HEADERS, auth=AUTH, json={}).status_code == 409


def test_no_call_routes_without_twilio_settings(monkeypatch, service):
    monkeypatch.setenv("OPS_TENANT", "alpha")
    monkeypatch.setenv("OPS_USER", AUTH[0])
    monkeypatch.setenv("OPS_PASSWORD", AUTH[1])
    monkeypatch.setenv("DEMO_ENABLED", "true")
    with TestClient(create_app(service)) as client:
        client.post("/demo/LOCAL-001", headers=HEADERS)
        c = case(service)
        assert "Call customer" not in client.get(f"/ops?case={c['id']}", auth=AUTH).text
        assert press(client, c["chat_id"]).status_code in (404, 405)
