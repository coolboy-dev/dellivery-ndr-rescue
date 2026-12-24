"""Contact policy and the durable no-response timer."""
from dataclasses import dataclass

from .copy import say
from .tms import Unavailable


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


def lock_contact(db, tenant, contact):
    # Serialize openings and opt-outs across different NDRs for the same contact.
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))", (tenant, contact))


def suppress(db, case):
    tenant, contact = case["tenant"], case["contact_ref"]
    action = db.execute(
        """INSERT INTO suppressions (tenant, contact_ref) VALUES (%s,%s)
           ON CONFLICT DO NOTHING RETURNING action_id""", (tenant, contact)
    ).fetchone()
    db.execute("""UPDATE conversations SET stopped=true, remind_at=NULL, owned=false,
                  details=CASE WHEN action_id IS NULL THEN '{}'::jsonb ELSE details END
                  WHERE tenant=%s AND contact_ref=%s""", (tenant, contact))
    record(db, case["id"], "customer", "STOP")
    return action


def sync_stop(service, case, action):
    tenant, awb = case["tenant"], case["awb"]
    try:
        service.gateway.call(tenant, service.tms.opt_out, tenant, awb, write=True,
                             headers={"Idempotency-Key": str(action["action_id"])})
    except Unavailable:
        pass
    return verify_stop(service, case, action)


def verify_stop(service, case, action):
    tenant, awb = case["tenant"], case["awb"]
    try:
        verified = service.gateway.call(tenant, service.tms.suppressed, tenant, awb)
    except Unavailable:
        verified = False
    with service.connect() as db:
        db.execute("UPDATE suppressions SET verified=verified OR %s WHERE action_id=%s",
                   (verified, action["action_id"]))
        record(db, case["id"], "tms", "Opt-out verified" if verified else "Opt-out needs review")
    return Turn([], needs_review=not verified)


def remind_one(db):
    # The timeline is also the web chat inbox, so delivery and marking sent
    # occur in the same transaction, even with concurrent workers.
    case = db.execute(
        """SELECT id, language, reminded_at FROM conversations
           WHERE remind_at<=now() AND NOT stopped AND NOT owned AND phase IN ('collect','confirm')
           ORDER BY remind_at LIMIT 1 FOR UPDATE SKIP LOCKED"""
    ).fetchone()
    if not case:
        return False
    cid = case["id"]
    if case["reminded_at"]:
        db.execute("UPDATE conversations SET remind_at=NULL, phase='handoff' WHERE id=%s", (cid,))
        record(db, cid, "system", "No reply after reminder. Queued for the desk.")
    else:
        reply(db, cid, say(case["language"], "reminder"))
        # A YES to "Can we help?" must not confirm an hour-old proposal.
        db.execute("""UPDATE conversations SET reminded_at=now(), remind_at=now()+interval '1 hour',
                      phase='collect' WHERE id=%s""", (cid,))
    return True
