"""Contract checks for the real HTTP adapter. Every upstream request stays offline."""
import json
from dataclasses import asdict
from uuid import UUID

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from rescue.api import create_app
from rescue.contact import suppress
from rescue.sandbox import Sandbox
from rescue.service import Rescue
from rescue.tms import Unavailable

ROOT = "/api/eval/conversations"
KEY = "synthetic-eval-credential"
EVENT = {
    "awb": "CASE-123", "ndr_id": "ndr-123", "status": "open", "brand": "Snitch",
    "reason_code": "CUSTOMER_NOT_REACHABLE", "attempted_at": "2026-12-20T07:30:00Z",
    "customer": {"preferred_language": "ta", "phone": "9000000000"},
    "address": {"city": "Bengaluru", "line1": "Private street"},
}


class Wire:
    """Minimal HTTP simulation. Keep independent request and shipment state."""

    def __init__(self, fault=None):
        self.fault = fault
        self.calls = []
        self.writes = []
        self.created = []
        self.shipment = {"awb": EVENT["awb"], "status": "NDR", "next_attempt": None,
                         "payment_mode": "COD", "opted_out": False,
                         "timeline": [{"event": "DELIVERY_FAILED"}]}

    def __call__(self, request):
        assert request.url.host == "d2fx6o52qv8n2b.cloudfront.net"
        assert request.headers["authorization"] == "Bearer " + KEY
        assert KEY not in str(request.url)
        path = request.url.path
        self.calls.append(path)
        if path == "/v1/ndr":
            params = request.url.params
            if "awb" in params:
                assert dict(params) == {"awb": EVENT["awb"]}
                return httpx.Response(200, json={"data": [EVENT]})
            number = int(params["page"])
            assert params["status"] == "open" and params["per_page"] == "50"
            return httpx.Response(200, json={"data": [EVENT], "page": number,
                                            "next_page": 2 if number == 1 else None})
        if path.startswith("/v1/pincodes/"):
            return httpx.Response(200, json={"valid": True, "serviceable": path.endswith("560038")})
        if request.method == "GET":
            assert path == "/v1/shipments/CASE-123"
            if self.fault == "busy" or (self.writes and self.fault == "unreadable"):
                return httpx.Response(500)
            return httpx.Response(200, json=self.shipment)
        assert request.method == "POST"
        if path == "/v1/sandbox/ndr":
            self.created.append(json.loads(request.content))
            return httpx.Response(201, json={"awb": EVENT["awb"], "ndr_id": EVENT["ndr_id"]})
        body = json.loads(request.content)
        action_id = request.headers["Idempotency-Key"]
        UUID(action_id)
        self.writes.append((path, body, action_id))
        if self.fault == "before" and len(self.writes) == 1:
            return httpx.Response(503)
        if path == "/v1/shipments/CASE-123/reattempt":
            assert body == {"date": "2026-12-22", "slot": "morning", "note": action_id}
            self.shipment.update(status="REATTEMPT_SCHEDULED",
                                 next_attempt={"date": body["date"], "slot": body["slot"]})
            evidence = {"event": "REATTEMPT_SCHEDULED",
                        "detail": "another action" if self.fault == "wrong" else action_id}
        elif path == "/v1/shipments/CASE-123/address":
            assert body == {"line1": "Flat 10, Lake Road", "landmark": "Gate A",
                            "city": "Bengaluru", "pincode": "560038"}
            self.shipment["address"] = body
            evidence = {"event": "ADDRESS_UPDATED"}
        elif path == "/v1/shipments/CASE-123/payment-mode":
            assert body == {"mode": "prepaid"}
            self.shipment.update(payment_mode="PREPAID_PENDING", payment_link="private-link")
            evidence = {"event": "PAYMENT_LINK_SENT"}
        elif path == "/v1/shipments/CASE-123/rto":
            assert set(body) == {"reason"}
            self.shipment["status"] = "RTO_CONFIRMED"
            evidence = {"event": "RTO_CONFIRMED"}
        else:
            assert path == "/v1/shipments/CASE-123/opt-out" and body == {}
            self.shipment["opted_out"] = True
            evidence = {"event": "CUSTOMER_OPTED_OUT"}
        self.shipment["timeline"].append(evidence)
        if self.fault == "lost":
            raise httpx.ReadTimeout("simulated lost response")
        if self.fault == "after":
            return httpx.Response(500)
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def sandbox(service, monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "true")
    vault = Fernet.generate_key().decode()
    wire = Wire()

    def fresh(owner=None):
        tms = Sandbox(service.dsn, vault, owner_key=owner, transport=httpx.MockTransport(wire))
        return Rescue(service.dsn, tms, clock=service.clock)

    return wire, fresh


def begin(client):
    response = client.post(ROOT, json={"awb": EVENT["awb"], "tms_api_key": KEY})
    assert response.status_code == 200 and KEY not in response.text
    assert "பார்சலுக்கு" in response.json()["messages"][0]["text"]
    return ROOT + "/" + response.json()["conversation_id"] + "/messages"


@pytest.mark.parametrize("fault", ["lost", "after", "before", "wrong", "unreadable"])
def test_retry_only_after_an_unchanged_read_and_never_claim_wrong_booking(sandbox, fault, caplog):
    wire, fresh = sandbox
    wire.fault = fault
    with TestClient(create_app(fresh())) as client:
        url = begin(client)
        result = client.post(url, json={"text": "tomorrow morning"})
        assert "confirm" in result.text and not wire.writes
    # The fresh service has no owner key and must retrieve the encrypted evaluator key.
    with TestClient(create_app(fresh())) as client:
        result = client.post(url, json={"text": "yes"})
        if fault in ("wrong", "unreadable"):
            assert result.status_code == 200 and "booked" not in result.text
        else:
            assert result.status_code == 200 and "booked" in result.text
        client.post(url, json={"text": "yes"})
    assert len(wire.writes) == (2 if fault == "before" else 1)
    if fault == "lost":
        assert len(wire.calls) == 4  # lookup, preflight, write, one reconciliation read
    if fault == "before":
        assert wire.writes[0] == wire.writes[1]
        assert wire.calls[2:5] == ["/v1/shipments/CASE-123/reattempt",
                                   "/v1/shipments/CASE-123", "/v1/shipments/CASE-123/reattempt"]
    assert len(wire.shipment["timeline"]) == 2
    with fresh().connect() as db:
        stored = db.execute("SELECT * FROM sandbox_credentials").fetchone()
        assert KEY.encode() not in stored["ciphertext"]
        assert "9000000000" not in str(db.execute("SELECT * FROM conversations").fetchall())
        phase = db.execute("SELECT phase FROM conversations").fetchone()["phase"]
        assert phase == ("review" if fault in ("wrong", "unreadable") else "booked")
    assert KEY not in caplog.text


@pytest.mark.parametrize("message,ending", [
    ("Flat 10, Lake Road, near Gate A, pincode 560038", "address"),
    ("return the parcel", "rto"), ("please switch to prepaid", "payment-mode"),
    ("STOP", "opt-out")
])
def test_sandbox_consent_and_write_contracts(sandbox, message, ending):
    wire, fresh = sandbox
    wire.fault = "lost"
    with TestClient(create_app(fresh())) as client:
        url = begin(client)
        result = client.post(url, json={"text": message})
        if message != "STOP":
            assert not wire.writes
            result = client.post(url, json={"text": "yes"})
        else:
            (ack,) = result.json()["messages"]  # Tamil chat, so the acknowledgement is Tamil
            assert ack["text"].startswith("சரி") and client.post(url, json={"text": "yes"}).json() == {"messages": []}
        assert result.status_code == 200 and "private-link" not in result.text
    assert len(wire.writes) == 1 and wire.writes[0][0].endswith("/" + ending)


def test_busy_shipment_check_keeps_the_proposal_for_a_second_yes(sandbox):
    wire, fresh = sandbox
    service = fresh()
    with TestClient(create_app(service)) as client:
        url = begin(client)
        client.post(url, json={"text": "tomorrow morning"})
        wire.fault = "busy"
        result = client.post(url, json={"text": "yes"})
        assert result.status_code == 200 and "booked" not in result.text and not wire.writes
        with service.connect() as db:
            assert db.execute("SELECT phase FROM conversations").fetchone()["phase"] == "confirm"
        wire.fault = None
        assert "2026-12-22" in client.post(url, json={"text": "yes"}).text
    assert len(wire.writes) == 1


def test_nonserviceable_pin_blocks_write(sandbox):
    wire, fresh = sandbox
    with TestClient(create_app(fresh())) as client:
        url = begin(client)
        r = client.post(url, json={"text": "Flat 10, Lake Road, near Gate A, pincode 999999"})
        assert "can't use" in r.text
        client.post(url, json={"text": "yes"})
    assert wire.calls[-1] == "/v1/pincodes/999999" and not wire.writes


def test_pagination_and_scope(sandbox, monkeypatch):
    wire, fresh = sandbox
    service = fresh(KEY)
    service.poll_once(service.tms.owner)
    service.poll_once(service.tms.owner)
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM ndr_events").fetchone()["count"] == 1
        assert db.execute("SELECT count(*) FROM conversations").fetchone()["count"] == 1
    assert len(wire.calls) == 2
    monkeypatch.setenv("OPS_USER", "desk")
    monkeypatch.setenv("OPS_PASSWORD", "test-only")
    with TestClient(create_app(fresh("unrelated"))) as client:
        assert "CASE-123" not in client.get("/ops", auth=("desk", "test-only")).text
    with TestClient(create_app(service)) as client:
        page = client.get("/ops", auth=("desk", "test-only")).text
        assert "Open chat" in page and "20 Dec · 13:00" in page
        assert "CASE-123" not in client.get("/").text


def test_stop_silences_its_shipment_not_others_sharing_a_phone(sandbox):
    # Observed on the real sandbox: every POST /v1/sandbox/ndr customer has the same phone.
    _, fresh = sandbox
    service = fresh()
    other = {**EVENT, "awb": "CASE-456", "ndr_id": "ndr-456"}
    first, second = (asdict(service.tms.event("t", item)) for item in (EVENT, other))
    cid, _ = service.open_event("t", "CASE-123", first)
    with service.connect() as db:
        suppress(db, db.execute("SELECT * FROM conversations WHERE id=%s", (cid,)).fetchone())
    assert service.open_event("t", "CASE-123", first) is None
    assert service.open_event("t", "CASE-456", second)[1]  # fresh greeting


def test_expired_key_cannot_be_substituted_by_owner_key(sandbox):
    wire, fresh = sandbox
    service = fresh("unrelated")
    with TestClient(create_app(service)) as client:
        begin(client)
    with service.connect() as db:
        db.execute("UPDATE sandbox_credentials SET expires_at=now()")
    tenant = service.tms.identify(SecretStr(KEY))
    with pytest.raises(Unavailable):
        service.tms.credential(tenant)
    service.tms.expire()
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM sandbox_credentials").fetchone()["count"] == 0


def test_try_page_opens_a_fresh_case_on_the_owner_tenant_only(sandbox):
    wire, fresh = sandbox
    browser = {"X-NDR": "browser"}
    with TestClient(create_app(fresh(KEY))) as client:
        assert "Be the customer" in client.get("/").text
        assert client.post("/try/CUSTOMER_NOT_REACHABLE", json={"text": "ta"}).status_code == 403
        assert client.post("/try/BOGUS", headers=browser, json={"text": "ta"}).status_code == 422
        assert client.post("/try/ADDRESS_ISSUE", headers=browser, json={"text": "fr"}).status_code == 422
        opened = client.post("/try/CUSTOMER_NOT_REACHABLE", headers=browser, json={"text": "ta"})
        assert opened.status_code == 200
        page = client.get("/chat/" + opened.json()["chat_id"]).text
        assert "பார்சலுக்கு" in page and "data-say=" in page and KEY not in page
    assert wire.created == [{"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "ta",
                             "customer_name": "Test Customer"}]
    with TestClient(create_app(fresh())) as client:  # no owner tenant, no public cases
        assert "Be the customer" not in client.get("/").text
        assert client.post("/try/CUSTOMER_NOT_REACHABLE", headers=browser,
                           json={"text": "en"}).status_code == 404


def test_brand_from_the_tms_reaches_the_greeting_and_the_desk(sandbox):
    wire, fresh = sandbox
    with TestClient(create_app(fresh())) as client:
        begin(client)
    service = fresh(KEY)
    service.poll_once(service.tms.owner)
    with service.connect() as db:
        assert db.execute("SELECT brand FROM conversations").fetchone()["brand"] == "Snitch"
        assert db.execute("SELECT brand FROM ndr_events").fetchone()["brand"] == "Snitch"
        greeting = db.execute("SELECT detail FROM timeline WHERE actor='bot' ORDER BY seq").fetchone()["detail"]
    assert greeting.startswith("Snitch சார்பாக வணக்கம்!")
