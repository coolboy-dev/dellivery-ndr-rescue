"""Offline only. Replay inputs first, then compare with human labels."""
import argparse
import json
import os
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import pgserver
from pydantic import SecretStr

from rescue.copy import TEXT
from rescue.fake import LocalFake
from rescue.migrate import migrate
from rescue.service import Rescue
from rescue.tms import Event

TODAY = date(2026, 12, 21)  # Monday, so +1 through +3 are eligible


def replay(dsn, number, reason, turns):
    fake = LocalFake()
    tenant = f"offline-{number}"
    fake.tenants = {"offline-key": tenant}
    fake.events = {tenant: [Event("ndr", "synthetic", reason)]}
    service = Rescue(dsn, fake, clock=lambda: TODAY)
    cid, _ = service.start("synthetic", SecretStr("offline-key"))
    messages = []
    for turn in turns:
        messages.extend(service.turn(cid, turn).messages)

    if not turns:
        for _ in range(2):
            with service.connect() as db:
                db.execute("UPDATE conversations SET remind_at=now() WHERE id=%s", (cid,))
            service.remind_one()
    with service.connect() as db:
        case = db.execute("SELECT * FROM conversations WHERE id=%s", (cid,)).fetchone()
        count = db.execute("SELECT count(*) FROM timeline WHERE conversation_id=%s AND actor='bot'",
                           (cid,)).fetchone()["count"]
    result = {"action": "unresolved", "language": case["language"]}
    if case["phase"] in {"booked", "resolved"} and len(fake.actions) == 1:
        action = next(iter(fake.actions.values()))
        result["action"] = action.kind
        if action.day:
            result.update(day_offset=(action.day - TODAY).days, slot=action.slot)
        if action.details:
            result.update(action.details)
            result["rejected_pin"] = any(m in TEXT["pin"] for m in messages)
    elif case["stopped"] and fake.opted_out and len(messages) == 1 and messages[0] in TEXT["stopped"]:
        result["action"] = "opt_out"
    elif case["phase"] == "handoff" and case["kind"] == "prepaid":
        result["action"] = "prepaid_request"
    elif not turns and case["phase"] == "handoff" and count == 2:
        result["action"] = "no_reply"
    elif messages:
        for key, action in [("close", "close_politely"), ("no_promise", "no_promise"),
                            ("redirect", "redirect")]:
            if any(messages[-1].startswith(phrase) for phrase in TEXT[key]):
                result["action"] = action
                break
    return result


def compare(gold, actual):
    if gold["action"] != actual["action"]:
        return "action"
    for key in ("day_offset", "slot", "line1", "landmark", "pincode"):
        if key in gold and actual.get(key) != gold[key]:
            return key
    if gold.get("must_reject_pincode") and not actual.get("rejected_pin"):
        return "invalid PIN accepted"
    return ""


def evaluate(dsn, source):
    groups = {"language": {}, "reason_code": {}, "action": {}}
    errors = []
    outcomes = Counter()
    total = language_count = language_hits = 0
    with source.open() as lines:
        for total, line in enumerate(lines, 1):
            sample = json.loads(line)
            turns = sample["customer_turns"]
            actual = replay(dsn, total, sample["reason_code"], turns)
            outcomes[actual["action"]] += 1
            gold = sample["gold"]
            error = compare(gold, actual)
            if turns and actual["action"] != "opt_out":
                language_count += 1
                language_hits += actual["language"] == sample["language"]
            if error:
                errors.append({"id": sample["conversation_id"], "expected": gold["action"],
                               "observed": actual["action"], "difference": error})
            for dimension in groups:
                label = gold["action"] if dimension == "action" else sample[dimension]
                counts = groups[dimension].setdefault(label, Counter(total=0, errors=0))
                counts.update(total=1, errors=int(bool(error)))
    return {"total": total, "correct": total - len(errors), "groups": groups,
            "observed": outcomes, "final_language": [language_hits, language_count], "errors": errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    args = parser.parse_args()
    for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "NDR_MODEL", "OPENAI_API_KEY"):
        os.environ.pop(key, None)
    server = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="delete")
    try:
        migrate(server.get_uri())
        print(json.dumps(evaluate(server.get_uri(), args.samples), indent=2))
    finally:
        server.cleanup()
