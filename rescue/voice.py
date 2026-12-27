"""Bonus: the desk phones a customer who has not replied, over Twilio.

A key press becomes the same text the matching chat chip sends, so service.turn() still
applies every rule: explicit YES, STOP, brand policy, preflight and TMS read-back.
"""
import base64
import hashlib
import hmac
import os
from urllib.parse import parse_qsl
from uuid import UUID
from xml.sax.saxutils import escape

import httpx
from fastapi import Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .contact import record
from .copy import say

SETTINGS = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "VOICE_TEST_TO", "PUBLIC_URL")
VOICES = {"en": ("en-IN", "Google.en-IN-Standard-A"), "hinglish": ("en-IN", "Google.en-IN-Standard-A"),
          "hi": ("hi-IN", "Google.hi-IN-Standard-A"), "ta": ("ta-IN", "Google.ta-IN-Standard-A")}


def settings():
    values = {name: os.getenv(name, "") for name in SETTINGS}
    return values if all(values.values()) else None


def can_call(case):
    # Address fixes need typed text, and a pending write must not be disturbed.
    return (not case["stopped"] and not case["owned"] and case["action_id"] is None
            and case["phase"] in ("collect", "confirm", "handoff") and case["reason"] != "ADDRESS_ISSUE")


def signed(token, url, params, signature):
    """Twilio's X-Twilio-Signature: HMAC-SHA1 of the URL plus sorted POST fields."""
    data = url + "".join(key + value for key, value in sorted(params))
    expected = base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(expected, signature or "")


def mount(app, service, tenant, chips, guards):
    config = settings()
    base = config["PUBLIC_URL"].rstrip("/")

    def load(db, where, value):
        case = db.execute(f"SELECT * FROM conversations WHERE {where}=%s AND tenant=%s FOR UPDATE",
                          (value, tenant)).fetchone()
        if not case:
            raise HTTPException(404, "Unknown case")
        return case

    @app.post("/ops/{cid}/call", dependencies=[Depends(guard) for guard in guards])
    def call(cid: UUID):
        with service.connect() as db:
            case = load(db, "id", cid)
            if not can_call(case):
                raise HTTPException(409, "This case cannot be called now")
            sid = config["TWILIO_ACCOUNT_SID"]
            # ponytail: To is the one verified test phone (sandbox numbers are fake);
            # a production build would dial the customer's number from the TMS.
            try:
                placed = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                                    auth=(sid, config["TWILIO_AUTH_TOKEN"]), timeout=10,
                                    data={"To": config["VOICE_TEST_TO"], "From": config["TWILIO_FROM"],
                                          "Url": f"{base}/voice/{case['chat_id']}"})
            except httpx.HTTPError:
                placed = None
            if placed is None or placed.status_code != 201:
                raise HTTPException(502, "Twilio did not place the call")
            # A person chose to call, so a no-reply hand-off goes back to the assistant.
            db.execute("""UPDATE conversations SET remind_at=NULL,
                          kind=CASE WHEN phase='handoff' THEN NULL ELSE kind END,
                          details=CASE WHEN phase='handoff' THEN '{}'::jsonb ELSE details END,
                          phase=CASE WHEN phase='handoff' THEN 'collect' ELSE phase END
                          WHERE id=%s""", (cid,))
            record(db, cid, "operator", "Placed a voice call")
        return {"ok": True}

    def step(token, digits):
        with service.connect() as db:
            case = load(db, "chat_id", token)
            options = chips(case, service.clock())
            if not digits:
                record(db, case["id"], "system", "Voice call answered")
                last = db.execute("""SELECT detail FROM timeline WHERE conversation_id=%s AND actor='bot'
                                     ORDER BY seq DESC LIMIT 1""", (case["id"],)).fetchone()
                lead = [say(case["language"], case["reason"]) if case["phase"] == "collect" or not last
                        else last["detail"]]
        if digits == "0":
            lead = service.turn(case["id"], "STOP").messages
        elif digits.isdigit() and 0 < int(digits) <= len(options):
            lead = service.turn(case["id"], options[int(digits) - 1][1]).messages
        elif digits:
            lead = []
        with service.connect() as db:
            case = load(db, "chat_id", token)
        return twiml(case, lead, f"{base}/voice/{token}")

    def twiml(case, lead, action):
        lang = case["language"]
        locale, voice = VOICES[lang]

        def speak(text):
            return f'<Say language="{locale}" voice="{voice}">{escape(text)}</Say>'

        body = "".join(speak(text) for text in lead)
        options = chips(case, service.clock())
        if options:
            menu = [say(lang, "press", n=n, option=label.replace(" · ", " "))
                    for n, (label, _) in enumerate(options, 1)] + [say(lang, "press_stop")]
            body += f'<Gather numDigits="1" timeout="8" action="{action}">{speak(" ".join(menu))}</Gather>'
        body += speak(say(lang, "call_bye")) + "<Hangup/>"
        return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>',
                        media_type="application/xml")

    @app.post("/voice/{token}")
    async def answer(token: UUID, request: Request):
        params = parse_qsl((await request.body()).decode())
        if not signed(config["TWILIO_AUTH_TOKEN"], base + request.url.path, params,
                      request.headers.get("X-Twilio-Signature")):
            raise HTTPException(403, "Unsigned request")
        # ponytail: a YES writes and reads back inside this webhook; Twilio waits 15 s.
        return await run_in_threadpool(step, token, dict(params).get("Digits", ""))
