"""Internal data types and call policy. No sandbox URLs or wire formats."""
import random
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from uuid import UUID


@dataclass(frozen=True)
class Event:
    ndr_id: str
    awb: str
    reason: str
    preferred: str = "en"
    contact_ref: str | None = None
    city: str | None = None
    attempted_at: datetime | None = None
    brand: str | None = None


@dataclass(frozen=True)
class Booking:
    tenant: str
    ndr_id: str
    awb: str
    day: date | None
    slot: str | None
    action_id: UUID
    kind: str = "reattempt"
    details: dict | None = None


class RemoteError(Exception):
    def __init__(self, status: int, retry_after: str | None = None):
        super().__init__(status)
        self.status = status
        self.retry_after = retry_after


class Unavailable(Exception):
    """Safe to surface without carrying a raw upstream response."""


class TransientFailure(Unavailable):
    """A transport error or retryable status. The write might have committed."""


def retry_seconds(value: str | None) -> float:
    if not value:
        return 0
    try:
        if value.strip().isdigit():
            return int(value)
        delay = parsedate_to_datetime(value) - datetime.now(timezone.utc)
        return max(0, delay.total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


class Gateway:
    """All page reads, writes, and verification calls share this policy."""

    def __init__(self, connect):
        self.connect = connect

    def reserve(self, tenant):
        # Use database time after acquiring the lock. Never sleep holding it.
        with self.connect() as db:
            db.execute("INSERT INTO tms_budget (tenant) VALUES (%s) ON CONFLICT DO NOTHING",
                       (tenant,))
            row = db.execute("SELECT * FROM tms_budget WHERE tenant=%s FOR UPDATE",
                             (tenant,)).fetchone()
            now = db.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
            recent = [t for t in row["requests"] if now - t < timedelta(minutes=1)]
            if row["blocked_until"] and row["blocked_until"] > now:
                return (row["blocked_until"] - now).total_seconds()
            if len(recent) >= 30:
                return (min(recent) + timedelta(minutes=1) - now).total_seconds()
            db.execute("UPDATE tms_budget SET requests=%s WHERE tenant=%s",
                       (recent + [now], tenant))
            return 0

    def block(self, tenant, seconds):
        with self.connect() as db:
            db.execute("""UPDATE tms_budget
                          SET blocked_until=greatest(blocked_until,clock_timestamp()+%s)
                          WHERE tenant=%s""", (timedelta(seconds=seconds), tenant))

    def call(self, tenant, operation, *args, write=False, **kwargs):
        # Spend at most two seconds waiting between attempts in a synchronous turn.
        deadline = time.monotonic() + 2
        attempts = 1 if write else 3
        for attempt in range(attempts):
            wait = self.reserve(tenant)
            if wait:
                if time.monotonic() + wait > deadline:
                    raise Unavailable
                time.sleep(wait)
                if self.reserve(tenant):
                    raise Unavailable
            try:
                return operation(*args, timeout=3.0, **kwargs)
            except RemoteError as exc:
                delay = retry_seconds(exc.retry_after)
                if delay:
                    self.block(tenant, delay)
                if exc.status not in (408, 429, 500, 502, 503, 504):
                    raise Unavailable from None
            except (TimeoutError, ConnectionError):
                delay = 0
            pause = max(delay, random.uniform(0.05, 0.15) * 2**attempt)
            if attempt + 1 == attempts or time.monotonic() + pause > deadline:
                raise TransientFailure
            time.sleep(pause)
