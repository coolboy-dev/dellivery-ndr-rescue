"""All desk queries are scoped to the operator's configured tenant."""
import re

from fastapi import HTTPException

from .contact import record, verify_stop
from .understand import PRIVATE, PROMISE

REASONS = {
    "CUSTOMER_NOT_REACHABLE": "Customer unreachable",
    "ADDRESS_ISSUE": "Address issue",
    "FUTURE_DELIVERY_REQUESTED": "Later delivery requested",
    "CUSTOMER_REFUSED": "Delivery refused",
    "COD_NOT_READY": "Cash not ready",
}

LABELS = {
    "collect": "Awaiting reply", "confirm": "Confirming", "verifying": "Verifying",
    "review": "Check write", "handoff": "Needs desk", "closed": "Closed",
    "booked": "Re-attempt booked", "resolved": "Resolved", "owned": "With agent",
    "stopped": "Opted out", "opt_out_review": "Check opt-out",
}


def status(row):
    if row.get("opt_out_review"):
        return "opt_out_review"
    if row["phase"] == "review":
        return "review"
    if row["stopped"]:
        return "stopped"
    if row["owned"]:
        return "owned"
    return row["phase"]


def dashboard(db, tenant, search, reason):
    metrics = db.execute(
        """WITH shipments AS (
               SELECT awb, min(coalesce(attempted_at, opened_at)) AS started, min(resolved_at) AS finished,
                      bool_or(phase='booked') AS booked
               FROM conversations WHERE tenant=%s GROUP BY awb)
           SELECT count(*) AS contacted, count(finished) AS resolved,
                  count(*) FILTER (WHERE booked) AS booked,
                  percentile_cont(0.5) WITHIN GROUP (
                    ORDER BY extract(epoch FROM finished-started)) AS seconds
           FROM shipments""", (tenant,)
    ).fetchone()
    total, seconds = metrics["contacted"], metrics["seconds"]
    metrics["rate"] = f'{100 * metrics["booked"] / total:.1f}%' if total else "—"
    metrics["median"] = "—" if seconds is None else (
        "<1m" if seconds < 60 else f"{int(seconds // 60)}m")
    cases = db.execute(
        """SELECT c.id, c.chat_id, c.awb, c.reason, c.language, c.phase, c.stopped, c.owned,
                  c.kind, c.brand, c.opened_at, c.action_id, s.verified=false AS opt_out_review,
                  (SELECT max(occurred_at) FROM timeline WHERE conversation_id=c.id) AS updated
           FROM conversations c LEFT JOIN suppressions s USING (tenant, contact_ref)
           WHERE c.tenant=%s AND strpos(lower(c.awb || ' ' || coalesce(c.brand, '')), lower(%s))>0
                 AND (%s='' OR c.reason=%s)
           ORDER BY updated DESC, c.awb""", (tenant, search, reason, reason)
    ).fetchall()
    for row in cases:
        row["status"] = status(row)
        row["queue"] = {
            "booked": "resolved", "resolved": "resolved", "review": "desk", "handoff": "desk",
            "owned": "desk", "opt_out_review": "desk", "closed": "closed", "stopped": "closed"
        }.get(row["status"], "active")
    return metrics, cases


def history(db, cid, *, customer=False):
    rows = db.execute(
        """SELECT actor, detail, occurred_at, public_message FROM timeline
           WHERE conversation_id=%s ORDER BY seq""", (cid,)
    ).fetchall()
    if customer:
        return [r for r in rows if r["actor"] in {"customer", "bot"} or r["public_message"]]
    return rows


def operate(service, tenant, cid, action, text):
    with service.connect() as db:
        case = db.execute("SELECT * FROM conversations WHERE id=%s AND tenant=%s FOR UPDATE",
                          (cid, tenant)).fetchone()
        if not case:
            raise HTTPException(404, "Unknown case")
        if action == "check-stop" and case["stopped"]:
            intent = db.execute("""SELECT action_id FROM suppressions
                                   WHERE tenant=%s AND contact_ref=%s AND NOT verified""",
                                (tenant, case["contact_ref"])).fetchone()
            if intent:
                record(db, cid, "operator", "Requested opt-out read-back")
                db.commit()
                verify_stop(service, case, intent)
            return
        if action == "check" and case["phase"] == "review":
            db.commit()
            service.recover_one(operator_case=cid)
            return
        if case["stopped"] or case["phase"] in {"closed", "resolved", "booked"}:
            raise HTTPException(409, "Contact is closed")
        if action == "take" and not case["owned"]:
            db.execute("UPDATE conversations SET owned=true, remind_at=NULL, unread_opening=false WHERE id=%s", (cid,))
            record(db, cid, "operator", "Desk took over")
        elif action == "release" and case["owned"]:
            # Never accept a stale YES after an agent changed the discussion.
            db.execute("""UPDATE conversations SET owned=false,
                          phase=CASE WHEN phase IN ('confirm','handoff') THEN 'collect' ELSE phase END,
                          kind=CASE WHEN action_id IS NULL THEN NULL ELSE kind END,
                          details=CASE WHEN action_id IS NULL THEN '{}'::jsonb ELSE details END
                          WHERE id=%s""", (cid,))
            record(db, cid, "operator", "Returned to assistant")
        elif action == "message" and case["owned"] and text.strip():
            if PRIVATE.search(text) or re.search(PROMISE, text, re.I):
                raise HTTPException(422, "Avoid private details, payment links and commercial promises")
            db.execute("""INSERT INTO timeline (conversation_id,actor,detail,public_message)
                          VALUES (%s,'operator',%s,true)""", (cid, text.strip()))
        else:
            raise HTTPException(409, "Refresh the case before continuing")
