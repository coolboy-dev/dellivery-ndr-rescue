from dataclasses import replace
from datetime import date
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from rescue.api import create_app
from rescue.understand import interpret

START = "/api/eval/conversations"


def start(client, key="local-alpha", awb="LOCAL-001"):
    return client.post(START, json={"awb": awb, "tms_api_key": key})


def send(client, cid, text):
    return client.post(f"{START}/{cid}/messages", json={"text": text})


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("EVAL_ENABLED", raising=False)
    with TestClient(create_app()) as client:
        assert start(client).status_code == 404
        assert send(client, "unknown", "yes").status_code == 404


def test_exact_contract_and_durable_history(client, service, caplog):
    opening = start(client)
    assert opening.status_code == 200
    body = opening.json()
    assert set(body) == {"conversation_id", "messages"}
    cid = body["conversation_id"]
    assert UUID(cid).version == 4
    assert len(body["messages"]) == 1
    assert set(body["messages"][0]) == {"text"}
    assert "couldn't reach you" in body["messages"][0]["text"]

    proposal = send(client, cid, "Deliver tomorrow in the afternoon please")
    assert proposal.json() == {"messages": [{"text":
        "Re-attempt on 2026-12-22 afternoon IST? Reply YES to confirm or send a different date and slot."
    }]}
    assert not service.tms.bookings
    confirmation = send(client, cid, "Yes, correct")
    assert confirmation.status_code == 200
    assert confirmation.json() == {"messages": [{"text":
        "Re-attempt booked for 2026-12-22 afternoon IST."
    }]}
    with service.connect() as db:
        case = db.execute("SELECT * FROM conversations WHERE id=%s", (cid,)).fetchone()
        history = db.execute("SELECT * FROM timeline WHERE conversation_id=%s ORDER BY seq",
                             (cid,)).fetchall()
    booking = service.tms.read_booking("alpha", "LOCAL-NDR-1")
    assert case["phase"] == "booked" and case["action_id"] == booking.action_id
    assert [row["actor"] for row in history] == [
        "tms", "bot", "customer", "bot", "customer", "system", "tms", "bot"]
    assert "local-alpha" not in str([case, history, body, caplog.text])


def test_lookup_and_key_isolation(client, service, caplog):
    assert start(client, awb="absent").status_code == 404
    assert start(client, key="wrong").status_code == 404
    malformed = client.post(START, json={"tms_api_key": "private-value"})
    assert malformed.status_code == 422
    assert "private-value" not in malformed.text + caplog.text
    first = start(client).json()["conversation_id"]
    assert start(client).json() == {"conversation_id": first, "messages": []}
    second = start(client, "local-beta").json()["conversation_id"]
    assert first != second
    send(client, second, "today evening")
    send(client, second, "yes")
    assert list(service.tms.bookings) == [("beta", "LOCAL-NDR-1")]


def test_replacement_and_ambiguous_turn(client, service):
    cid = start(client).json()["conversation_id"]
    for text in ["yes", "today morning", "yes but no", "yes", "today evening", "tomorrow morning"]:
        send(client, cid, text)
        assert not service.tms.bookings
    send(client, cid, "confirm")
    booking = service.tms.read_booking("alpha", "LOCAL-NDR-1")
    assert (booking.day, booking.slot) == (date(2026, 12, 22), "morning")


def test_stop_is_acknowledged_once_then_silent(client, service):
    cid = start(client).json()["conversation_id"]
    send(client, cid, "tomorrow morning")
    assert send(client, cid, "  sToP ").json() == {
        "messages": [{"text": "Done. You won't get any more messages about this delivery."}]}
    for text in ["yes", "today evening", "STOP"]:
        assert send(client, cid, text).json() == {"messages": []}
    assert not service.tms.bookings


def test_date_rechecked_at_confirmation(client, service):
    cid = start(client).json()["conversation_id"]
    send(client, cid, "today morning")
    service.clock = lambda: date(2026, 12, 22)
    send(client, cid, "yes")
    assert not service.tms.bookings


@pytest.mark.parametrize("text", [
    "2026-12-20 morning", "2026-12-17 morning", "2026-12-22 evening",
    "2026-02-30 afternoon", "today noon", "maybe tomorrow morning",
])
def test_reject_sunday_past_too_far_invalid_or_ambiguous(text):
    assert interpret(text, "en", date(2026, 12, 18))[1] != "reattempt"


MONDAY = date(2026, 12, 21)


@pytest.mark.parametrize("text,day,slot", [
    ("Wednesday evening", date(2026, 12, 23), "evening"),
    ("tomorrow 10am", date(2026, 12, 22), "morning"),
    ("kal 3 pm", date(2026, 12, 22), "afternoon"),
    ("tonight", MONDAY, "evening"),
    ("this afternoon", MONDAY, "afternoon"),
    ("tomorrow, Tuesday, at 10:30 am", date(2026, 12, 22), "morning"),
    ("बुधवार शाम", date(2026, 12, 23), "evening"),
    ("புதன்கிழமை மாலை", date(2026, 12, 23), "evening"),
])
def test_weekdays_and_clock_times_inside_the_window(text, day, slot):
    assert interpret(text, "en", MONDAY)[1:4] == ("reattempt", day, slot)


@pytest.mark.parametrize("text", [
    "Friday evening", "Sunday morning", "Monday morning", "next Wednesday evening",
    "tomorrow after 5 pm", "tomorrow 11pm", "Wednesday 10am or 3pm", "tomorrow Wednesday morning",
])
def test_weekday_or_clock_outside_policy_is_not_proposed(text):
    assert interpret(text, "en", MONDAY)[1] != "reattempt"


def test_lost_acknowledgement(client, service):
    cid = start(client).json()["conversation_id"]
    send(client, cid, "2026-12-24 morning")
    original = service.tms.reschedule

    def write_then_timeout(booking, **kwargs):
        with service.connect() as db:
            row = db.execute("SELECT phase, action_id FROM conversations WHERE id=%s",
                             (cid,)).fetchone()
        assert row == {"phase": "verifying", "action_id": booking.action_id}
        original(booking, **kwargs)
        raise TimeoutError

    service.tms.reschedule = Mock(side_effect=write_then_timeout)
    result = send(client, cid, "yes")
    assert result.status_code == 200 and "booked" in result.text
    assert send(client, cid, "yes").json() == {"messages": []}
    service.tms.reschedule.assert_called_once()


@pytest.mark.parametrize("failure", ["mismatch", "timeout", "missing"])
def test_uncertain_result_never_replays(client, service, failure):
    cid = start(client).json()["conversation_id"]
    send(client, cid, "tomorrow morning")
    service.tms.reschedule = Mock(wraps=service.tms.reschedule)
    read = service.tms.read_booking

    def uncertain(tenant, ndr, *, timeout):
        if failure == "timeout":
            raise TimeoutError
        if failure == "mismatch":
            return replace(read(tenant, ndr), slot="evening")
        return None

    service.tms.read_booking = uncertain
    for _ in range(2):
        result = send(client, cid, "yes")
        assert result.status_code == 200
        assert "can't verify" in result.text and "booked" not in result.text
    service.tms.reschedule.assert_called_once()
    with service.connect() as db:
        assert db.execute("SELECT phase FROM conversations").fetchone()["phase"] == "review"
