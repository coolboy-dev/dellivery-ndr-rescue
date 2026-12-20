from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import Mock
from uuid import UUID

import pytest
from pydantic import SecretStr

from rescue.service import Rescue
from rescue.tms import Event, RemoteError, Unavailable, retry_seconds

START = "/api/eval/conversations"
KEY = SecretStr("local-alpha")
REASON = "CUSTOMER_NOT_REACHABLE"


def open_case(client, awb="LOCAL-001"):
    return client.post(START, json={"awb": awb, "tms_api_key": "local-alpha"})


def proposal(service):
    cid, _ = service.start("LOCAL-001", KEY)
    service.turn(cid, "tomorrow morning")
    return cid


def test_resume_past_failed_page_and_deduplicate(client, service):
    fake = service.tms
    events = [Event(str(i), f"AWB-{i}", REASON) for i in range(101)]
    fake.events["alpha"] = events[:50] + [events[0]] + events[50:]
    original = fake.page

    def fail_second(tenant, token, *, timeout):
        if token == "50":
            raise RemoteError(500)
        return original(tenant, token, timeout=timeout)

    fake.page = Mock(side_effect=fail_second)
    assert open_case(client, "AWB-100").status_code == 503
    assert fake.page.call_count == 4
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM ndr_events").fetchone()["count"] == 50

    fake.page = Mock(wraps=original)
    resumed = Rescue(service.dsn, fake)
    cid, _ = resumed.start("AWB-100", KEY)
    assert [call.args[1] for call in fake.page.call_args_list] == ["50", "100"]
    assert open_case(client, "AWB-100").json() == {"conversation_id": str(cid), "messages": []}
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM ndr_events").fetchone()["count"] == 101
        assert db.execute("SELECT count(*) FROM conversations").fetchone()["count"] == 1


def test_rolling_budget_shared_across_operations_and_workers(service):
    cid = proposal(service)  # one feed page
    service.turn(cid, "yes")  # one write and one verification
    workers = [service, Rescue(service.dsn, service.tms)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        waits = list(pool.map(lambda i: workers[i % 2].gateway.reserve("alpha"), range(32)))
    assert waits.count(0) == 27
    assert all(0 < wait <= 60 for wait in waits if wait)
    assert service.gateway.reserve("beta") == 0
    with service.connect() as db:
        db.execute("""UPDATE tms_budget SET requests[1]=now()-interval '61 seconds'
                      WHERE tenant='alpha'""")
    assert service.gateway.reserve("alpha") == 0
    assert service.gateway.reserve("alpha") > 0


def test_long_retry_after_is_shared_without_blocking_turn(client, service):
    service.tms.page = Mock(side_effect=RemoteError(429, "90"))
    assert open_case(client).status_code == 503
    other = Rescue(service.dsn, service.tms)
    assert other.gateway.reserve("alpha") > 60
    assert open_case(client).status_code == 503
    service.tms.page.assert_called_once()
    future = format_datetime(datetime.now(timezone.utc) + timedelta(minutes=2), usegmt=True)
    assert 110 < retry_seconds(future) <= 120
    assert retry_seconds("invalid") == 0


def test_transient_reads_succeed_after_backoff(client, service, monkeypatch):
    waits = []
    monkeypatch.setattr("rescue.tms.time.sleep", waits.append)
    service.tms.page = Mock(side_effect=[
        RemoteError(429, "0"), RemoteError(500), (service.tms.events["alpha"], None)
    ])
    assert open_case(client).status_code == 200
    assert service.tms.page.call_count == 3
    assert 0.05 <= waits[0] <= 0.15 and 0.10 <= waits[1] <= 0.30
    assert all(c.kwargs["timeout"] == 3 for c in service.tms.page.call_args_list)


def test_permanent_failure_does_not_retry(client, service):
    service.tms.page = Mock(side_effect=RemoteError(403))
    assert open_case(client).status_code == 503
    service.tms.page.assert_called_once()


def test_write_committed_before_500(client, service):
    cid = proposal(service)
    write = service.tms.reschedule

    def fail_after_commit(booking, **kwargs):
        write(booking, **kwargs)
        raise RemoteError(500)

    service.tms.reschedule = Mock(side_effect=fail_after_commit)
    result = client.post(f"{START}/{cid}/messages", json={"text": "yes"})
    assert result.status_code == 200 and "booked" in result.text
    service.tms.reschedule.assert_called_once()
    booking = service.tms.reschedule.call_args.args[0]
    assert isinstance(booking.action_id, UUID)
    options = service.tms.reschedule.call_args.kwargs
    assert options["headers"] == {"Idempotency-Key": str(booking.action_id)}
    write(booking, **options)  # exercise the fake's deduplication in isolation
    with pytest.raises(RemoteError):
        write(replace(booking, slot="evening"), **options)
    assert len(service.tms.actions) == 1


@pytest.mark.parametrize("applied", [False, True])
def test_recover_after_crash_never_writes(service, applied):
    cid = proposal(service)
    write = service.tms.reschedule

    def crash(booking, **kwargs):
        if applied:
            write(booking, **kwargs)
        raise RuntimeError("simulated process loss")

    service.tms.reschedule = Mock(side_effect=crash)
    with pytest.raises(RuntimeError, match="simulated process loss"):
        service.turn(cid, "confirm")
    resumed = Rescue(service.dsn, service.tms)
    assert not resumed.recover_one()  # respect the live request's lease
    with resumed.connect() as db:
        db.execute("UPDATE conversations SET check_after=now()")
    with ThreadPoolExecutor(max_workers=2) as pool:
        claimed = list(pool.map(lambda _: resumed.recover_one(), range(2)))
    assert sum(claimed) == 1
    assert not resumed.recover_one()
    service.tms.reschedule.assert_called_once()
    with resumed.connect() as db:
        phase = db.execute("SELECT phase FROM conversations").fetchone()["phase"]
        assert phase == ("booked" if applied else "review")
        assert db.execute("SELECT count(*) FROM timeline WHERE actor='bot'").fetchone()["count"] == 2


def test_operator_can_recheck_without_writing_or_contacting(service):
    cid = proposal(service)
    read = service.tms.read_booking
    service.tms.read_booking = Mock(return_value=None)
    assert service.turn(cid, "yes").needs_review
    service.turn(cid, "stop")
    service.tms.read_booking = read
    service.tms.reschedule = Mock()
    assert service.recover_one(operator_case=cid)
    assert not service.recover_one(operator_case=cid)
    service.tms.reschedule.assert_not_called()
    with service.connect() as db:
        assert db.execute("SELECT phase, stopped FROM conversations").fetchone() == {
            "phase": "booked", "stopped": True}
        rows = db.execute("SELECT actor FROM timeline ORDER BY seq DESC LIMIT 2").fetchall()
        assert [row["actor"] for row in rows] == ["tms", "operator"]


def test_concurrent_confirmations_only_write_once(service):
    cid = proposal(service)
    service.tms.reschedule = Mock(wraps=service.tms.reschedule)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: service.turn(cid, "yes"), range(2)))
    assert sum("booked" in str(r.messages) for r in results) == 1
    service.tms.reschedule.assert_called_once()


def test_repeating_token_fails_closed(service):
    service.tms.page = Mock(return_value=([], "stuck"))
    with pytest.raises(Unavailable):
        service.feed.find("alpha", "absent")
    assert service.tms.page.call_count == 2


def test_timeout_is_bounded(client, service):
    service.tms.latency = 4
    service.tms.page = Mock(wraps=service.tms.page)
    assert open_case(client).status_code == 503
    assert service.tms.page.call_count == 3
    assert not service.tms.actions


def test_write_throttled_goes_to_review_without_replay(service):
    cid = proposal(service)
    service.tms.reschedule = Mock(side_effect=RemoteError(429, "90"))
    service.tms.read_booking = Mock()
    assert service.turn(cid, "yes").needs_review
    assert service.turn(cid, "yes").needs_review
    service.tms.reschedule.assert_called_once()
    service.tms.read_booking.assert_not_called()
    with service.connect() as db:
        assert db.execute("SELECT phase FROM conversations").fetchone()["phase"] == "review"


def test_poll_opens_once_and_first_evaluator_retrieves_greeting(client, service):
    service.poll_once("alpha")
    service.poll_once("alpha")
    opening = open_case(client).json()
    assert "couldn't reach" in opening["messages"][0]["text"]
    assert open_case(client).json()["messages"] == []
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM timeline WHERE actor='bot'").fetchone()["count"] == 1
        assert db.execute("SELECT count(*) FROM conversations").fetchone()["count"] == 1
