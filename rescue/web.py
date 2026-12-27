import os
import secrets
from datetime import timedelta
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, SecretStr

from .copy import LANGS
from .brands import policy
from .dialogue import Proposal
from .sandbox import Sandbox
from .slots import eligible
from .tms import Unavailable
from . import voice
from .ops import LABELS, REASONS, dashboard, history, operate, status

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(reasons=REASONS, labels=LABELS, can_call=voice.can_call)
templates.env.filters["ist"] = lambda value: value.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")
templates.env.filters["stamp"] = lambda value: value.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b · %H:%M")
basic = HTTPBasic()

# Tap-to-send replies. Each is ordinary customer text that the same rules parse.
YES = {"en": "Yes", "hi": "हाँ", "hinglish": "haan", "ta": "ஆம்"}
SLOT_WORDS = {"en": ("morning", "afternoon", "evening"), "hinglish": ("subah", "dopahar", "shaam"),
              "hi": ("सुबह", "दोपहर", "शाम"), "ta": ("காலை", "மதியம்", "மாலை")}
RETURN = {"en": "Return it", "hi": "वापस भेज दो", "hinglish": "wapas bhej do",
          "ta": "திருப்பி அனுப்புங்கள்"}
PREPAID = {"en": "I'll pay online", "hi": "ऑनलाइन भुगतान करूँगा", "hinglish": "online pay karo",
           "ta": "ஆன்லைனில் பணம் செலுத்துவேன்"}


def quick_replies(case, today):
    """(label, text) pairs for the customer's next likely answer, or none."""
    if case["stopped"] or case["owned"]:
        return []
    lang = case["language"]
    if case["phase"] == "confirm":
        return [(YES[lang], YES[lang])]
    if case["phase"] != "collect" or case["reason"] == "ADDRESS_ISSUE":
        return []
    allowed = policy(case.get("brand"))["actions"]  # never offer what the brand forbids
    days = [today + timedelta(days=n) for n in (1, 2, 3) if eligible(today + timedelta(days=n), today)]
    chips = [(f"{day:%a %d %b} · {word}", f"{day.isoformat()} {word}")
             for day in days[:2] for word in SLOT_WORDS[lang]] if "reattempt" in allowed else []
    if case["reason"] == "CUSTOMER_REFUSED" and "rto" in allowed:
        chips.insert(0, (RETURN[lang], RETURN[lang]))
    if case["reason"] == "COD_NOT_READY" and "prepaid" in allowed:
        chips.insert(0, (PREPAID[lang], PREPAID[lang]))
    return chips


class Input(BaseModel):
    text: str = Field(default="", max_length=2000)


def browser_post(request: Request):
    # Only same-origin script can add this header. No CORS permissions are granted.
    if request.headers.get("X-NDR") != "browser":
        raise HTTPException(403, "Browser request required")


def mount(app, service, demo, tenant):
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    user, password = os.getenv("OPS_USER"), os.getenv("OPS_PASSWORD")
    desk = bool(user and password and tenant)
    sandbox = isinstance(service.tms, Sandbox)
    # Public try-it page: real sandbox cases on the owner's test tenant, never another tenant.
    tryable = sandbox and service.tms.owner is not None and not demo
    calls = desk and voice.settings() is not None
    common = {"demo": demo, "desk": desk, "sandbox": sandbox, "tryable": tryable, "calls": calls}

    def operator(credentials: HTTPBasicCredentials = Depends(basic)):
        valid_user = secrets.compare_digest(credentials.username.encode(), user.encode())
        valid_pass = secrets.compare_digest(credentials.password.encode(), password.encode())
        if not (valid_user and valid_pass):
            raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Basic"})

    def page(request, template, **data):
        return templates.TemplateResponse(request, template, {**common, **data},
                                          headers={"Cache-Control": "no-store"})

    @app.get("/")
    def home(request: Request):
        events = service.tms.events["alpha"] if demo else []
        return page(request, "home.html", events=events)

    def chat_link(result):
        if not result:
            raise HTTPException(409, "Unavailable or opted out")
        with service.connect() as db:
            return db.execute("SELECT chat_id FROM conversations WHERE id=%s",
                              (result[0],)).fetchone()

    if demo:
        @app.post("/demo/{awb}", dependencies=[Depends(browser_post)])
        def demo_chat(awb: str):
            return chat_link(service.start(awb, SecretStr("local-alpha")))

    if tryable:
        @app.post("/try/{reason}", dependencies=[Depends(browser_post)])
        def try_case(reason: str, body: Input):
            if reason not in REASONS or body.text not in LANGS:
                raise HTTPException(422, "Unknown case type or language")
            # ponytail: anyone can open cases here; the owner's 30/min TMS budget is the cap.
            try:
                awb = service.gateway.call(service.tms.owner, service.tms.create, reason, body.text,
                                           write=True)
                return chat_link(service.start(awb, service.tms.owner_key))
            except Unavailable:
                raise HTTPException(503, "The delivery sandbox is busy. Try again in a minute.") from None

    def find_chat(db, token):
        case = db.execute("SELECT * FROM conversations WHERE chat_id=%s", (token,)).fetchone()
        if not case:
            raise HTTPException(404, "Unknown chat")
        return case

    @app.get("/chat/{token}")
    def chat(request: Request, token: UUID):
        with service.connect() as db:
            case = find_chat(db, token)
            rows = history(db, case["id"], customer=True)
            # Only the customer sees their current unmasked proposal.
            if case["phase"] == "confirm" and case["details"] and not case["stopped"]:
                for row in reversed(rows):
                    if row["actor"] == "bot":
                        row["detail"] = Proposal(case["language"], "ask_address_update",
                                                 details=case["details"]).render()
                        break
            return page(request, "chat.html", case=case, rows=rows, status=status(case),
                        chips=quick_replies(case, service.clock()))

    @app.post("/chat/{token}", dependencies=[Depends(browser_post)])
    def chat_turn(token: UUID, body: Input):
        if not body.text.strip():
            raise HTTPException(422, "Message required")
        with service.connect() as db:
            cid = find_chat(db, token)["id"]
        outcome = service.turn(cid, body.text)
        return {"review": outcome.needs_review}

    if not desk:
        return
    if calls:  # registered before the generic /ops/{cid}/{action} route
        voice.mount(app, service, tenant, quick_replies, (operator, browser_post))

    @app.get("/ops", dependencies=[Depends(operator)])
    def ops(request: Request, case: UUID | None = None, q: str = "", queue: str = "all", reason: str = ""):
        with service.connect() as db:
            metrics, found = dashboard(db, tenant, q[:64], reason)
            cases = [c for c in found if queue == "all" or c["queue"] == queue]
            # A takeover moves the case out of Active while the agent is typing.
            active = next((c for c in found if c["id"] == case), None)
            if not case and cases:
                active = cases[0]
            rows = history(db, active["id"]) if active else []
            return page(request, "ops.html", metrics=metrics, cases=cases, active=active,
                        rows=rows, selected=case, q=q[:64], queue=queue, reason=reason)

    @app.post("/ops/{cid}/{action}", dependencies=[Depends(operator), Depends(browser_post)])
    def change(cid: UUID, action: str, body: Input):
        operate(service, tenant, cid, action, body.text)
        return {"ok": True}
