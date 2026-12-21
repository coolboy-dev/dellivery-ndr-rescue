"""Local simulation only. These methods and page tokens are NOT a sandbox API."""
from threading import Lock

from pydantic import SecretStr

from .tms import Booking, Event, RemoteError


class LocalFake:
    preflight = False

    tenants = {"local-alpha": "alpha", "local-beta": "beta"}

    def __init__(self, demo=False):
        self.events = {
            tenant: [Event("LOCAL-NDR-1", "LOCAL-001", "CUSTOMER_NOT_REACHABLE")]
            for tenant in self.tenants.values()
        }
        if demo:
            self.events["alpha"].extend([
                Event("LOCAL-NDR-2", "LOCAL-002", "ADDRESS_ISSUE", "hi"),
                Event("LOCAL-NDR-3", "LOCAL-003", "CUSTOMER_REFUSED", "hinglish"),
                Event("LOCAL-NDR-4", "LOCAL-004", "COD_NOT_READY", "ta"),
                Event("LOCAL-NDR-5", "LOCAL-005", "FUTURE_DELIVERY_REQUESTED"),
            ])
        self.opted_out = set()
        self.bookings = {}
        self.actions = {}
        self.lock = Lock()
        self.latency = 0.0

    def check_timeout(self, timeout):
        # Simulate transport timeouts deterministically, without waiting.
        if self.latency > timeout:
            raise TimeoutError

    def identify(self, key: SecretStr):
        return self.tenants.get(key.get_secret_value())

    def page(self, tenant, token, *, timeout):
        self.check_timeout(timeout)
        start = int(token or 0)
        events = self.events[tenant]
        end = start + 50
        return events[start:end], str(end) if end < len(events) else None

    def serviceable(self, tenant, pin, *, timeout):
        self.check_timeout(timeout)
        # Synthetic rejection to exercise a valid-looking but unserved PIN.
        return pin != "999999"

    def opt_out(self, tenant, contact, *, timeout, headers):
        self.check_timeout(timeout)
        with self.lock:
            self.opted_out.add((tenant, contact))

    def suppressed(self, tenant, contact, *, timeout):
        self.check_timeout(timeout)
        return (tenant, contact) in self.opted_out

    def inspect(self, action, *, timeout):
        saved = self.read_booking(action.tenant, action.ndr_id, timeout=timeout)
        return "verified" if saved == action else "review"

    def write(self, action, **options):
        method = self.reschedule if action.kind == "reattempt" else self.save
        method(action, **options)

    def reschedule(self, booking: Booking, **options):
        return self.save(booking, **options)

    def save(self, booking: Booking, *, timeout, headers):
        if booking.kind not in {"reattempt", "address_update", "rto", "prepaid"}:
            raise RemoteError(400)
        # Simulate Idempotency-Key = action_id. Never overwrite a prior action.
        self.check_timeout(timeout)
        if headers.get("Idempotency-Key") != str(booking.action_id):
            raise RemoteError(400)
        key = booking.tenant, headers["Idempotency-Key"]
        with self.lock:
            if key in self.actions:
                if self.actions[key] != booking:
                    raise RemoteError(409)
                return
            self.actions[key] = booking
            self.bookings[booking.tenant, booking.ndr_id] = booking

    def read_booking(self, tenant: str, ndr_id: str, *, timeout=3) -> Booking | None:
        self.check_timeout(timeout)
        return self.bookings.get((tenant, ndr_id))
