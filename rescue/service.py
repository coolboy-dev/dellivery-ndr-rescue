from dataclasses import dataclass
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from pydantic import SecretStr

from .feed import Feed
from .tms import Booking, Gateway, Unavailable
from .slots import eligible, parse_slot, today_ist

ASK = ("Choose morning, afternoon or evening from today through three days "
       "ahead, except Sunday. Send a date and slot, e.g. YYYY-MM-DD morning.")
OPENING = "We couldn't reach you for your cash-on-delivery parcel. " + ASK
HOLD = "I can't verify the booking. Please wait for a manual check."


def record(db, cid, actor, detail):
    db.execute("INSERT INTO timeline (conversation_id, actor, detail) VALUES (%s,%s,%s)",
               (cid, actor, detail))


@dataclass
class Turn:
    messages: list[str]
    needs_review: bool = False


def reply(db, cid, message, *, needs_review=False):
    record(db, cid, "bot", message)
    return Turn([message], needs_review)


class Rescue:
    def __init__(self, dsn: str, tms, clock=today_ist):
        self.dsn = dsn
        self.tms = tms
        self.clock = clock
        self.gateway = Gateway(self.connect)
        self.feed = Feed(self.connect, self.gateway, tms)

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def start(self, awb: str, key: SecretStr):
        tenant = self.tms.identify(key)
        if not tenant:
            return None
        event = self.feed.find(tenant, awb)
        if not event or event["reason"] != "CUSTOMER_NOT_REACHABLE":
            return None
        ndr = event["ndr_id"]
        with self.connect() as db:
            cid = uuid4()
            created = db.execute(
                """INSERT INTO conversations (id, tenant, ndr_id, awb, phase)
                   VALUES (%s,%s,%s,%s,'collect')
                   ON CONFLICT (tenant, ndr_id) DO NOTHING""",
                (cid, tenant, ndr, awb),
            )
            if not created.rowcount:
                prior = db.execute(
                    "SELECT id FROM conversations WHERE tenant=%s AND ndr_id=%s",
                    (tenant, ndr),
                ).fetchone()
                return prior["id"], []
            record(db, cid, "tms", event["reason"])
            return cid, reply(db, cid, OPENING).messages

    def turn(self, cid: UUID, text: str):
        words = " ".join(text.casefold().split())
        with self.connect() as db:
            case = db.execute("SELECT * FROM conversations WHERE id=%s FOR UPDATE",
                              (cid,)).fetchone()
            if not case:
                return None
            phase = case["phase"]
            if case["stopped"]:
                return Turn([])
            if words == "stop":
                record(db, cid, "customer", "STOP")
                db.execute("UPDATE conversations SET stopped=true WHERE id=%s", (cid,))
                return Turn([])
            if phase == "booked":
                return Turn([])
            if phase in ("verifying", "review"):
                return reply(db, cid, HOLD, needs_review=True)

            today = self.clock()
            if phase == "confirm" and words in {"yes", "yes, correct", "confirm"}:
                day, slot = case["delivery_day"], case["slot"]
                if eligible(day, today):
                    booking = Booking(case["tenant"], case["ndr_id"], case["awb"],
                                      day, slot, uuid4())
                    record(db, cid, "customer", f"Confirmed {day} {slot}")
                    db.execute(
                        """UPDATE conversations SET phase='verifying', action_id=%s,
                           check_after=now()+interval '2 minutes' WHERE id=%s""",
                        (booking.action_id, cid),
                    )
                    record(db, cid, "system", f"Requested {booking.action_id} {day} {slot}")
                    # The intent must be durable before the external side effect.
                    db.commit()
                    return self.write_and_check(cid, booking)

            choice = parse_slot(words, today)
            if choice:
                day, slot = choice
                record(db, cid, "customer", f"Proposed {day} {slot}")
                db.execute(
                    """UPDATE conversations SET phase='confirm', delivery_day=%s, slot=%s
                       WHERE id=%s""", (day, slot, cid),
                )
                return reply(db, cid, f"Re-attempt on {day} {slot} IST? Reply YES to confirm "
                                     "or send a different date and slot.")

            # An unclear turn invalidates the previous proposal. Don't retain free text.
            record(db, cid, "customer", "No valid slot or current confirmation")
            db.execute("""UPDATE conversations SET phase='collect', delivery_day=NULL,
                          slot=NULL WHERE id=%s""", (cid,))
            return reply(db, cid, ASK)

    def write_and_check(self, cid: UUID, booking: Booking):
        try:
            self.gateway.call(booking.tenant, self.tms.reschedule, booking, write=True,
                              headers={"Idempotency-Key": str(booking.action_id)})
        except Unavailable:
            # Even a server error can arrive after commit. Only read from here on.
            with self.connect() as db:
                record(db, cid, "tms", "No reliable acknowledgement. Checking booking.")
        return self.verify(cid, booking, notify=True)

    def verify(self, cid, booking, *, notify):
        try:
            actual = self.gateway.call(booking.tenant, self.tms.read_booking,
                                       booking.tenant, booking.ndr_id)
            verified = actual == booking
        except Unavailable:
            verified = False

        with self.connect() as db:
            case = db.execute("SELECT * FROM conversations WHERE id=%s FOR UPDATE",
                              (cid,)).fetchone()
            if case["action_id"] != booking.action_id or case["phase"] != "verifying":
                return Turn([], needs_review=True)
            record(db, cid, "tms", "Booking verified" if verified else "Booking unverified")
            db.execute("UPDATE conversations SET phase=%s, check_after=NULL WHERE id=%s",
                       ("booked" if verified else "review", cid))
            if case["stopped"] or not notify:
                return Turn([], needs_review=not verified)
            if not verified:
                return reply(db, cid, HOLD, needs_review=True)
            return reply(db, cid, f"Re-attempt booked for {booking.day} {booking.slot} IST.")

    def recover_one(self, *, operator_case: UUID | None = None):
        """Lease a stale intent or a specific review case. No write call here."""
        with self.connect() as db:
            if operator_case is None:
                case = db.execute(
                    """SELECT * FROM conversations WHERE phase='verifying' AND check_after<=now()
                       ORDER BY check_after LIMIT 1 FOR UPDATE SKIP LOCKED"""
                ).fetchone()
            else:
                case = db.execute(
                    "SELECT * FROM conversations WHERE id=%s AND phase='review' FOR UPDATE",
                    (operator_case,),
                ).fetchone()
            if not case:
                return False
            cid = case["id"]
            db.execute("""UPDATE conversations SET phase='verifying',
                          check_after=now()+interval '2 minutes' WHERE id=%s""", (cid,))
            record(db, cid, "operator" if operator_case else "system", "Requested read-back")
        booking = Booking(case["tenant"], case["ndr_id"], case["awb"],
                          case["delivery_day"], case["slot"], case["action_id"])
        self.verify(cid, booking, notify=False)
        return True
