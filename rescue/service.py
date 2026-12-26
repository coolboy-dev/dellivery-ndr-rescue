import random
import time
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import SecretStr

from .contact import Turn, lock_contact, record, remind_one, reply, suppress, sync_stop
from .brands import language_for, policy
from .copy import LANGS, opening, say
from .dialogue import Proposal, propose, safe_text
from .feed import Feed
from .slots import eligible, today_ist
from .tms import Booking, Gateway, TransientFailure, Unavailable
from .understand import STOP, YES, language, normal

REASONS = {"CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "CUSTOMER_REFUSED",
           "COD_NOT_READY", "FUTURE_DELIVERY_REQUESTED"}


def build_action(case, action_id):
    return Booking(case["tenant"], case["ndr_id"], case["awb"], case["delivery_day"],
                   case["slot"], action_id, case["kind"], case["details"])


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
        return self.open_event(tenant, awb, self.feed.find(tenant, awb, key))

    def poll_once(self, tenant):
        # Also drain indexed events after a crash between ingestion and outreach.
        self.feed.page(tenant)
        with self.connect() as db:
            pending = db.execute(
                """SELECT e.* FROM ndr_events e
                   LEFT JOIN conversations c USING (tenant, ndr_id)
                   LEFT JOIN suppressions s ON s.tenant=e.tenant
                       AND s.contact_ref=coalesce(e.contact_ref,e.awb)
                   WHERE e.tenant=%s AND c.id IS NULL AND s.action_id IS NULL
                       AND e.reason=ANY(%s) ORDER BY e.ndr_id LIMIT 50""",
                (tenant, sorted(REASONS)),
            ).fetchall()
        for event in pending:
            self.open_event(tenant, event["awb"], event, background=True)

    def open_event(self, tenant, awb, event, *, background=False):
        if not event or event["reason"] not in REASONS:
            return None
        ndr = event["ndr_id"]
        brand = event.get("brand")
        lang = language_for(brand, event["preferred"] if event["preferred"] in LANGS else "en")

        def greeting():
            text = opening(event["reason"], lang)
            if brand:
                text = say(lang, "greet_" + policy(brand)["tone"], brand=brand) + " " + text
            return text

        contact = event["contact_ref"] or awb
        with self.connect() as db:
            lock_contact(db, tenant, contact)
            if db.execute("SELECT 1 FROM suppressions WHERE tenant=%s AND contact_ref=%s",
                          (tenant, contact)).fetchone():
                return None
            cid = uuid4()
            created = db.execute(
                """INSERT INTO conversations (id,tenant,ndr_id,awb,phase,reason,language,contact_ref,remind_at,unread_opening,city,attempted_at,brand)
                   VALUES (%s,%s,%s,%s,'collect',%s,%s,%s,now()+interval '1 hour',%s,%s,%s,%s)
                   ON CONFLICT (tenant, ndr_id) DO NOTHING""",
                (cid, tenant, ndr, awb, event["reason"], lang, contact, background,
                 event["city"], event["attempted_at"], brand),
            )
            if not created.rowcount:
                prior = db.execute(
                    """SELECT id,unread_opening FROM conversations
                       WHERE tenant=%s AND ndr_id=%s FOR UPDATE""",
                    (tenant, ndr),
                ).fetchone()
                if prior["unread_opening"] and not background:
                    db.execute("UPDATE conversations SET unread_opening=false WHERE id=%s",
                               (prior["id"],))
                    return prior["id"], [greeting()]
                return prior["id"], []
            db.execute("""INSERT INTO timeline (conversation_id, actor, detail, occurred_at)
                          VALUES (%s, 'tms', %s, coalesce(%s, clock_timestamp()))""",
                       (cid, event["reason"], event["attempted_at"]))
            return cid, reply(db, cid, greeting()).messages

    def turn(self, cid: UUID, text: str):
        words = normal(text)
        with self.connect() as db:
            ref = db.execute("SELECT tenant, contact_ref FROM conversations WHERE id=%s",
                             (cid,)).fetchone()
            if not ref:
                return None
            lock_contact(db, ref["tenant"], ref["contact_ref"])
            case = db.execute("SELECT * FROM conversations WHERE id=%s FOR UPDATE",
                              (cid,)).fetchone()
            if case["stopped"]:
                return Turn([])
            if STOP.fullmatch(words):
                action = suppress(db, case)
                # One acknowledgement in the customer's language, then silence for good.
                lang = language(words, case["language"])
                lang = language_for(case["brand"], case["language"] if lang == "en" else lang, case["language"])
                ack = reply(db, cid, say(lang, "stopped"))
                db.commit()  # Local silence does not depend on upstream availability.
                synced = sync_stop(self, case, action) if action else Turn([])
                return Turn(ack.messages, synced.needs_review)

            db.execute("UPDATE conversations SET remind_at=NULL, unread_opening=false WHERE id=%s", (cid,))
            record(db, cid, "customer", safe_text(text, case))
            phase = case["phase"]
            if case["owned"] or phase in {"closed", "handoff", "booked", "resolved"}:
                return Turn([])
            lang = case["language"]
            if phase in {"verifying", "review"}:
                return reply(db, cid, say(lang, "hold"), needs_review=True)

            today = self.clock()
            if phase == "confirm" and words in YES:
                if case["kind"] != "reattempt" or eligible(case["delivery_day"], today):
                    booking = build_action(case, uuid4())
                    evidence = "unchanged"
                    if self.tms.preflight:
                        try:
                            evidence = self.gateway.call(booking.tenant, self.tms.inspect, booking)
                        except Unavailable:
                            # Nothing was sent. Keep the proposal so the same YES can be retried.
                            record(db, cid, "tms", "Shipment check unavailable. Nothing sent.")
                            return reply(db, cid, say(lang, "busy"))
                    if evidence != "unchanged":
                        # No upstream intent was sent. A fresh human check is needed.
                        db.execute("UPDATE conversations SET phase='handoff' WHERE id=%s", (cid,))
                        record(db, cid, "tms", "Cannot confirm unchanged shipment. Write blocked.")
                        return reply(db, cid, say(lang, "hold"), needs_review=True)
                    db.execute(
                        """UPDATE conversations SET phase='verifying', action_id=%s,
                           check_after=now()+interval '2 minutes' WHERE id=%s""",
                        (booking.action_id, cid),
                    )
                    record(db, cid, "system", f"Confirmed {booking.kind} · {booking.action_id}")
                    db.commit()
                    return self.write_and_check(cid, booking)

            def check_pin(pin):
                tenant = case["tenant"]
                ok = self.gateway.call(tenant, self.tms.serviceable, tenant, pin)
                record(db, cid, "tms", "PIN accepted" if ok else "PIN rejected")
                return ok

            choice = propose(case, text, today, check_pin)
            rules = policy(case["brand"])
            choice.language = language_for(case["brand"], choice.language, case["language"])
            if choice.phase == "confirm" and choice.kind not in rules["actions"]:
                # The brand does not allow the bot to confirm this action. A person decides.
                record(db, cid, "system", f"{choice.kind} not allowed for this brand")
                choice = Proposal(choice.language, "not_allowed", "handoff", choice.kind)
            # Every question restarts the no-reply timer; remind_one allows one reminder in total.
            db.execute("""UPDATE conversations SET phase=%s, kind=%s, language=%s,
                          delivery_day=%s, slot=%s, details=%s,
                          remind_at=CASE WHEN %s IN ('collect','confirm')
                                         THEN now()+interval '1 hour' END WHERE id=%s""",
                       (choice.phase, choice.kind, choice.language, choice.day,
                        choice.slot, Jsonb(choice.details), choice.phase, cid))
            record(db, cid, "bot", choice.render(masked=True))
            return Turn([choice.render()])

    def remind_one(self):
        with self.connect() as db:
            return remind_one(db)

    def inspect(self, action):
        try:
            return self.gateway.call(action.tenant, self.tms.inspect, action)
        except Unavailable:
            return "review"

    def write_and_check(self, cid: UUID, booking: Booking):
        for attempt in range(2):
            transient = False
            try:
                self.gateway.call(booking.tenant, self.tms.write, booking, write=True,
                                  headers={"Idempotency-Key": str(booking.action_id)})
            except Unavailable as error:
                transient = isinstance(error, TransientFailure)
                with self.connect() as db:
                    record(db, cid, "tms", "No reliable acknowledgement. Checking shipment.")
                if transient:
                    time.sleep(random.uniform(0.1, 0.3))
            evidence = self.inspect(booking)
            if attempt or not transient or evidence != "unchanged":
                break
            with self.connect() as db:
                current = db.execute("SELECT stopped, owned FROM conversations WHERE id=%s",
                                     (cid,)).fetchone()
                if current["stopped"] or current["owned"]:
                    break
                record(db, cid, "system", "No change observed. Retry with original action ID.")
        return self.finish(cid, booking, verified=evidence == "verified", notify=True)

    def finish(self, cid, booking, *, verified, notify):
        with self.connect() as db:
            case = db.execute("SELECT * FROM conversations WHERE id=%s FOR UPDATE",
                              (cid,)).fetchone()
            if case["action_id"] != booking.action_id or case["phase"] != "verifying":
                return Turn([], needs_review=True)
            record(db, cid, "tms", f"{booking.kind} verified" if verified else "Unverified change")
            phase = "booked" if booking.kind == "reattempt" else "resolved"
            db.execute("""UPDATE conversations SET phase=%s, check_after=NULL,
                          resolved_at=CASE WHEN %s THEN now() END,
                          details=CASE WHEN %s THEN '{}'::jsonb ELSE details END WHERE id=%s""",
                       (phase if verified else "review", verified, verified, cid))
            if case["stopped"] or case["owned"] or not notify:
                return Turn([], needs_review=not verified)
            lang = case["language"]
            if not verified:
                return reply(db, cid, say(lang, "hold"), needs_review=True)
            slot = say(lang, booking.slot) if booking.slot else ""
            return reply(db, cid, say(lang, booking.kind, date=booking.day, slot=slot))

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
        action = build_action(case, case["action_id"])
        self.finish(cid, action, verified=self.inspect(action) == "verified", notify=False)
        return True
