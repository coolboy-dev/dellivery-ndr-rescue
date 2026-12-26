from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from pydantic import SecretStr

from rescue.copy import TEXT
from rescue.contact import Turn
from rescue.model import approved_words
from rescue.service import Rescue
from rescue.tms import Event, RemoteError

KEY = SecretStr("local-alpha")


def start(service, reason="CUSTOMER_NOT_REACHABLE", lang="en"):
    service.tms.events["alpha"] = [Event("n", "parcel", reason, lang)]
    return service.start("parcel", KEY)


def state(service):
    with service.connect() as db:
        return db.execute("SELECT * FROM conversations").fetchone()


@pytest.mark.parametrize("lang,text,yes,word", [
    ("en", "Tomorrow afternoon", "yes", "afternoon"),
    ("hi", "कल दोपहर आना", "हाँ", "दोपहर"),
    ("hinglish", "kal dopahar aana", "haan", "dopahar"),
    ("ta", "நாளை மதியம் வாருங்கள்", "ஆம்", "மதியம்"),
])
def test_multilingual_routes(client, service, lang, text, yes, word):
    root = "/api/eval/conversations"
    body = client.post(root, json={"awb": "LOCAL-001", "tms_api_key": "local-alpha"}).json()
    url = f"{root}/{body['conversation_id']}/messages"
    result = client.post(url, json={"text": text})
    assert word in result.json()["messages"][0]["text"]
    assert state(service)["language"] == lang
    assert not service.tms.actions
    result = client.post(url, json={"text": yes})
    assert word in result.json()["messages"][0]["text"]
    assert state(service)["phase"] == "booked"


@pytest.mark.parametrize("pin", ["12345", "999999", "000000"])
def test_correct_pin_keeps_house_and_landmark(service, pin):
    cid, _ = start(service, "ADDRESS_ISSUE")
    result = service.turn(cid, f"Flat 7, Lake Road, near Clock Tower, pincode {pin}")
    assert "pincode" in result.messages[0]
    assert not service.tms.actions and state(service)["phase"] == "collect"
    result = service.turn(cid, "Use 560001")
    assert "Clock Tower" in result.messages[0]
    assert not service.tms.actions
    service.turn(cid, "yes")
    action = next(iter(service.tms.actions.values()))
    assert action.details == {"pincode": "560001", "line1": "Flat 7, Lake Road", "landmark": "Clock Tower"}
    assert state(service)["details"] == {}
    with service.connect() as db:
        assert "Lake Road" not in str(db.execute("SELECT * FROM timeline").fetchall())


def test_address_requires_landmark(service):
    cid, _ = start(service, "ADDRESS_ISSUE")
    service.turn(cid, "Flat 9, Mill Street, pin 560001")
    assert state(service)["phase"] == "collect"
    service.turn(cid, "landmark City Library")
    assert state(service)["phase"] == "confirm"
    service.turn(cid, "cancel it")
    assert not service.tms.actions
    service.turn(cid, "yes")
    assert state(service)["kind"] == "rto" and state(service)["details"] == {}


def test_not_ordered_and_change_of_mind(service):
    cid, _ = start(service, "CUSTOMER_REFUSED")
    assert "return" in service.turn(cid, "I never ordered this").messages[0]
    assert not service.tms.actions
    service.turn(cid, "tomorrow evening")
    service.turn(cid, "yes")
    assert next(iter(service.tms.actions.values())).kind == "reattempt"


def test_prepaid_requires_consent_and_confirms_link_only(service):
    cid, _ = start(service, "COD_NOT_READY")
    service.turn(cid, "Can I pay online?")
    assert state(service)["phase"] == "confirm"
    assert not service.tms.actions
    response = service.turn(cid, "yes")
    assert "pending" in response.messages[0]
    assert state(service)["phase"] == "resolved"
    assert next(iter(service.tms.actions.values())).kind == "prepaid"


@pytest.mark.parametrize("text,phase", [
    ("You are idiots", "closed"), ("bakwas service", "closed"), ("बकवास", "closed"),
    ("give a discount", "collect"),
    ("what's the score?", "collect"), ("maybe tomorrow morning", "collect"),
    ("yes but no", "collect"), ("cancel or tomorrow morning", "collect"),
    ("I don't want to cancel", "collect"),
])
def test_no_unsafe_confirmation(service, text, phase):
    cid, _ = start(service)
    service.turn(cid, "today evening")
    service.turn(cid, text)
    assert state(service)["phase"] == phase
    service.turn(cid, "yes")
    assert not service.tms.actions


def force_timer(service):
    with service.connect() as db:
        db.execute("UPDATE conversations SET remind_at=now() WHERE remind_at IS NOT NULL")


def test_one_reminder_then_handoff_across_restart(service):
    start(service)
    force_timer(service)
    fresh = Rescue(service.dsn, service.tms)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(lambda s: s.remind_one(), [service, fresh])) == 1
    force_timer(fresh)
    assert fresh.remind_one() and not fresh.remind_one()
    assert state(fresh)["phase"] == "handoff"
    with fresh.connect() as db:
        assert db.execute("SELECT count(*) FROM timeline WHERE actor='bot'").fetchone()["count"] == 2


def test_reply_postpones_reminder(service):
    cid, _ = start(service)
    with service.connect() as db:
        db.execute("UPDATE conversations SET remind_at=now()")
    service.turn(cid, "Not sure")
    assert not service.remind_one()  # due again an hour after the bot's question


def test_silence_mid_chat_gets_one_reminder_then_desk(service):
    cid, _ = start(service)
    service.turn(cid, "tomorrow morning")  # the bot now waits for YES
    force_timer(service)
    assert service.remind_one()
    assert state(service)["phase"] == "collect"
    service.turn(cid, "yes")  # answers "Can we help?", not the stale proposal
    assert not service.tms.actions
    force_timer(service)
    assert service.remind_one() and state(service)["phase"] == "handoff"
    with service.connect() as db:
        sent = db.execute("SELECT count(*) FROM timeline WHERE detail LIKE %s", ("One reminder%",))
        assert sent.fetchone()["count"] == 1


@pytest.mark.parametrize("text", ["You are idiots", "2026-12-22 morning", "STOP"])
def test_finished_turns_leave_no_timer(service, text):
    cid, _ = start(service)
    service.turn(cid, text)
    if text != "STOP":
        service.turn(cid, "yes")
    assert state(service)["remind_at"] is None


def test_stop_persists_even_if_opt_out_fails(service):
    service.tms.events["alpha"] = [
        Event(str(i), str(i), "COD_NOT_READY", contact_ref="same") for i in range(3)]
    first, _ = service.start("0", KEY)
    second, _ = service.start("1", KEY)
    service.tms.opt_out = Mock(side_effect=RemoteError(500))
    assert service.turn(first, "Please STOP!").needs_review
    assert service.turn(second, "tomorrow morning") == Turn([])
    assert not service.start("2", KEY)
    force_timer(service)
    assert not service.remind_one()
    service.tms.opt_out.assert_called_once()


def test_filtered_hint_cannot_execute_a_write(service, monkeypatch):
    assert approved_words("Mira 9898989898 Flat 5 Palm Road tomorrow morning") == "tomorrow morning"
    monkeypatch.setenv("NDR_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    result = Mock()
    result.json.return_value = {"choices": [{"message": {"content": '{"action":"write","confirm":true}'}}]}
    post = Mock(return_value=result)
    monkeypatch.setattr("rescue.model.httpx.post", post)
    cid, _ = start(service)
    service.turn(cid, "delivery for Mira 9898989898")
    assert "Mira" not in str(post.call_args) and "9898989898" not in str(post.call_args)
    assert not service.tms.actions


@pytest.mark.parametrize("message", ["STOP now", "stop sending texts", "message band karo", "STOP!"])
def test_optout_command_does_not_call_model(service, monkeypatch, message):
    cid, _ = start(service)
    hint = Mock()
    monkeypatch.setattr("rescue.understand.suggest", hint)
    (ack,) = service.turn(cid, message).messages
    assert ack in TEXT["stopped"]
    assert service.turn(cid, "yes").messages == []
    hint.assert_not_called()
    assert state(service)["stopped"] and service.tms.opted_out


def test_address_header_is_not_part_of_house(service):
    cid, _ = start(service, "ADDRESS_ISSUE")
    service.turn(cid, "Delivery address: 18 Oak Lane, near West Gate, 400021")
    assert state(service)["details"]["line1"] == "18 Oak Lane"


def test_model_hint_is_a_proposal_only(service, monkeypatch):
    cid, _ = start(service)
    monkeypatch.setenv("NDR_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    result = Mock()
    result.json.return_value = {"choices": [{"message": {"content": (
        '{"language":"en","topic":"slot","offset":3,"slot":"morning","tone":"thanks"}'
    )}}]}
    monkeypatch.setattr("rescue.model.httpx.post", Mock(return_value=result))
    response = service.turn(cid, "Please come early three days later")
    assert "Thanks" in response.messages[0] and "2026-12-24 morning" in response.messages[0]
    assert state(service)["phase"] == "confirm" and not service.tms.actions


def test_online_pay_in_hinglish_needs_consent_before_switch(service):
    cid, _ = start(service, "COD_NOT_READY")
    asked = service.turn(cid, "Online pay karna hai")
    assert "Prepaid" in asked.messages[0] and state(service)["phase"] == "confirm"
    assert not service.tms.actions
    service.turn(cid, "haan")
    assert state(service)["phase"] == "resolved" and state(service)["kind"] == "prepaid"
    assert len(service.tms.actions) == 1
