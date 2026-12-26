"""Adapter for the official v1.1 test sandbox. No caller-controlled hosts."""
import hmac
import re
from datetime import datetime

import httpx
import psycopg
from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

from .tms import Event, RemoteError, Unavailable

BASE = "https://d2fx6o52qv8n2b.cloudfront.net/v1/"
AWB = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Sandbox:
    preflight = True

    def __init__(self, dsn, vault_key, *, owner_key=None, transport=None):
        self.dsn = dsn
        self.vault = Fernet(vault_key)
        self.secret = vault_key.encode()
        self.owner_key = SecretStr(owner_key) if owner_key else None
        self.owner = self.identify(self.owner_key) if self.owner_key else None
        if owner_key and not self.owner:
            raise RuntimeError("Invalid sandbox owner credential")
        self.transport = transport  # tests can supply an httpx.MockTransport

    def alias(self, value):
        return hmac.digest(self.secret, value.encode(), "sha256").hex()

    def identify(self, key: SecretStr):
        token = key.get_secret_value()
        if not token or len(token) > 512 or not token.isascii() or not token.isprintable():
            return None
        return "sandbox-" + self.alias("tenant/" + token)

    def remember(self, tenant, key):
        # Only store credentials after a valid lookup or explicit server configuration.
        if tenant == self.owner:
            return
        encrypted = self.vault.encrypt(key.get_secret_value().encode())
        with psycopg.connect(self.dsn) as db:
            db.execute("""INSERT INTO sandbox_credentials VALUES (%s,%s,now()+interval '24 hours')
                          ON CONFLICT (tenant) DO UPDATE SET ciphertext=excluded.ciphertext,
                          expires_at=excluded.expires_at""", (tenant, encrypted))

    def expire(self):
        with psycopg.connect(self.dsn) as db:
            db.execute("DELETE FROM sandbox_credentials WHERE expires_at<=now()")

    def credential(self, tenant):
        if tenant == self.owner and self.owner_key:
            return self.owner_key
        with psycopg.connect(self.dsn) as db:
            row = db.execute("""SELECT ciphertext FROM sandbox_credentials
                                WHERE tenant=%s AND expires_at>now()""", (tenant,)).fetchone()
        if not row:
            raise Unavailable
        try:
            key = SecretStr(self.vault.decrypt(row[0]).decode())
        except InvalidToken:
            raise Unavailable from None
        if self.identify(key) != tenant:
            raise Unavailable
        return key

    def request(self, tenant, path, *, timeout, key=None, params=None, body=None, headers=None,
                reply=False):
        credential = key or self.credential(tenant)
        auth = {"Authorization": "Bearer " + credential.get_secret_value()}
        try:
            with httpx.Client(base_url=BASE, transport=self.transport, timeout=timeout) as client:
                result = client.request("GET" if body is None else "POST", path, params=params,
                                        json=body, headers={**auth, **(headers or {})})
        except httpx.HTTPError:
            raise ConnectionError from None
        if not result.is_success:
            raise RemoteError(result.status_code, result.headers.get("Retry-After"))
        if body is not None and not reply:
            return  # Acknowledgement alone never proves a change.
        try:
            data = result.json()
        except ValueError:
            raise Unavailable from None
        if not isinstance(data, dict):
            raise Unavailable
        return data

    def create(self, reason, language, *, timeout):
        """Open a synthetic NDR on the owner tenant with the documented POST /v1/sandbox/ndr."""
        result = self.request(self.owner, "sandbox/ndr", timeout=timeout, reply=True,
                              body={"reason_code": reason, "language": language,
                                    "customer_name": "Test Customer"})
        awb = result.get("awb") if isinstance(result, dict) else None
        if not isinstance(awb, str) or not AWB.fullmatch(awb):
            raise Unavailable
        return awb

    def event(self, tenant, item):
        try:
            customer = item["customer"]
            awb = item["awb"]
            if not AWB.fullmatch(awb):
                raise Unavailable
            # ponytail: opt-out scope is the shipment, matching the TMS opt-out endpoint.
            # Sandbox NDRs share one phone, so a phone digest silenced every later case.
            # Per-customer scope needs a trustworthy customer ID agreed with Legal and TMS.
            contact = awb
            stamp = datetime.fromisoformat(item["attempted_at"]) if item.get("attempted_at") else None
            if stamp and not stamp.tzinfo:
                raise Unavailable
            brand = item.get("brand")
            if brand is not None and (not isinstance(brand, str) or len(brand) > 80):
                raise Unavailable
            return Event(item["ndr_id"], awb, item["reason_code"],
                         customer.get("preferred_language") or "en", contact,
                         item["address"]["city"], stamp, brand)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Unavailable from None

    def lookup(self, tenant, awb, key, *, timeout):
        if not AWB.fullmatch(awb):
            return None
        try:
            result = self.request(tenant, "ndr", key=key, params={"awb": awb}, timeout=timeout)
        except RemoteError as exc:
            if exc.status in (401, 403, 404):
                return None
            raise
        rows = result.get("data")
        if not isinstance(rows, list):
            raise Unavailable
        if (len(rows) != 1 or not isinstance(rows[0], dict) or rows[0].get("awb") != awb
                or rows[0].get("status") != "open"):
            return None
        event = self.event(tenant, rows[0])
        self.remember(tenant, key)
        return event

    def page(self, tenant, token, *, timeout):
        number = int(token or 1)
        result = self.request(tenant, "ndr", timeout=timeout,
                              params={"status": "open", "page": number, "per_page": 50})
        if (result.get("page") != number or not isinstance(result.get("data"), list)
                or "next_page" not in result):
            raise Unavailable
        following = result["next_page"]
        if following is not None and (type(following) is not int or following <= number):
            raise Unavailable
        return [self.event(tenant, item) for item in result["data"]], (
            str(following) if following is not None else None)

    def serviceable(self, tenant, pin, *, timeout):
        if not re.fullmatch("[1-9][0-9]{5}", pin):
            return False
        result = self.request(tenant, "pincodes/" + pin, timeout=timeout)
        return result.get("valid") is True and result.get("serviceable") is True

    def shipment(self, tenant, awb, *, timeout):
        result = self.request(tenant, "shipments/" + awb, timeout=timeout)
        if result.get("awb") != awb:
            raise Unavailable
        return result

    def opt_out(self, tenant, awb, *, headers, timeout):
        self.request(tenant, "shipments/" + awb + "/opt-out", body={}, headers=headers, timeout=timeout)

    def suppressed(self, tenant, awb, *, timeout):
        return self.shipment(tenant, awb, timeout=timeout).get("opted_out") is True

    def write(self, action, *, headers, timeout):
        if action.kind == "reattempt":
            endpoint = "reattempt"
            body = {"date": action.day.isoformat(), "slot": action.slot, "note": str(action.action_id)}
        elif action.kind == "address_update":
            endpoint = "address"
            body = {k: action.details[k] for k in ("line1", "landmark", "city", "pincode")}
        elif action.kind == "prepaid":
            endpoint, body = "payment-mode", {"mode": "prepaid"}
        elif action.kind == "rto":
            endpoint, body = "rto", {"reason": "Customer confirmed return to sender"}
        else:
            raise Unavailable
        self.request(action.tenant, f"shipments/{action.awb}/{endpoint}", body=body,
                     headers=headers, timeout=timeout)

    def inspect(self, action, *, timeout):
        # One read after a timeout can prove success, justify a same-key retry
        # or leave the result for manual review. Do not spend another rate slot.
        shipment = self.shipment(action.tenant, action.awb, timeout=timeout)
        if self.unchanged(shipment):
            return "unchanged"
        if self.matches(action, shipment):
            return "verified"
        return "review"

    @staticmethod
    def unchanged(shipment):
        events = shipment.get("timeline")
        return (shipment.get("status") == "NDR" and shipment.get("opted_out") is False
                and shipment.get("payment_mode") == "COD" and "next_attempt" in shipment
                and shipment["next_attempt"] is None and isinstance(events, list)
                and bool(events) and all(isinstance(e, dict) and e.get("event") == "DELIVERY_FAILED"
                                         for e in events))

    @staticmethod
    def matches(action, shipment):
        history = shipment.get("timeline")
        if not isinstance(history, list) or not all(isinstance(e, dict) for e in history):
            return False
        event = {"reattempt": "REATTEMPT_SCHEDULED", "prepaid": "PAYMENT_LINK_SENT",
                 "address_update": "ADDRESS_UPDATED", "rto": "RTO_CONFIRMED"}[action.kind]
        matches = [entry for entry in history if entry.get("event") == event]
        if len(matches) != 1:
            return False
        if action.kind == "reattempt":
            attempt = shipment.get("next_attempt")
            return (shipment.get("status") == event and isinstance(attempt, dict)
                    and attempt.get("date") == action.day.isoformat()
                    and attempt.get("slot") == action.slot
                    and str(action.action_id) in str(matches[0].get("detail", "")))
        if action.kind == "address_update":
            address = shipment.get("address")
            return isinstance(address, dict) and all(
                address.get(k) == action.details[k] for k in ("line1", "landmark", "city", "pincode"))
        if action.kind == "prepaid":
            return shipment.get("payment_mode") == "PREPAID_PENDING"
        return shipment.get("status") == "RTO_CONFIRMED"
