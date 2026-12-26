"""Propose a resolution or ask for more information. No mutations here."""
import re
from dataclasses import dataclass, field
from datetime import date

from .copy import say
from .tms import Unavailable
from .understand import ADDRESS, PIN, PRIVATE, YES, address_parts, interpret, normal


@dataclass
class Proposal:
    language: str
    prompt: str
    phase: str = "collect"
    kind: str | None = None
    day: date | None = None
    slot: str | None = None
    details: dict = field(default_factory=dict)
    warm: bool = False

    def render(self, *, masked=False):
        fields = self.details
        address = "[address]" if masked else ", ".join(
            fields[k] for k in ("line1", "landmark", "city", "pincode") if fields.get(k))
        text = say(self.language, self.prompt, address=address, date=self.day,
                   slot=say(self.language, self.slot) if self.slot else "")
        if self.prompt == "no_promise":
            text += " " + say(self.language, "redirect")
        if self.warm:
            text = say(self.language, "thanks") + " " + text
        return text


def propose(case, text, today, check_pin):
    lang, kind, day, slot, warm = interpret(text, case["language"], today)
    if kind == "private":
        if case["kind"] == "address_update" and len(PIN.findall(text)) > 1:
            fields = dict(case["details"])
            fields.pop("pincode", None)
            return Proposal(lang, "pin", kind="address_update", details=fields)
        return Proposal(lang, "private")
    if kind == "close" or (kind == "decline" and case["phase"] != "confirm"):
        return Proposal(lang, "close", "closed")
    if kind == "decline":
        return Proposal(lang, "redirect")
    if kind in {"rto", "prepaid"}:
        return Proposal(lang, "ask_" + kind, "confirm", kind)
    if kind == "no_promise":
        return Proposal(lang, kind)
    if kind == "reattempt":
        if case["kind"] == kind:
            day = day or case["delivery_day"]
            slot = slot or case["slot"]
        if day and slot and day >= today:
            return Proposal(lang, "ask_reattempt", "confirm", kind, day, slot, warm=warm)
        return Proposal(lang, "slot", kind=kind, day=day, slot=slot)
    address_context = case["reason"] == "ADDRESS_ISSUE" or case["kind"] == "address_update"
    if kind == "address_update" or (address_context and (PIN.search(text) or re.search(r"\d", text))):
        fields = address_parts(text, case["details"])
        pin = fields.get("pincode")
        if pin:
            try:
                valid = bool(re.fullmatch("[1-9][0-9]{5}", pin)) and check_pin(pin)
            except Unavailable:
                return Proposal(lang, "hold", "handoff", "address_update", details=fields)
            if not valid:
                fields.pop("pincode")
                return Proposal(lang, "pin", kind="address_update", details=fields)
        if all(fields.get(key) for key in ("line1", "landmark", "pincode")):
            if case["city"]:
                fields["city"] = case["city"]
            return Proposal(lang, "ask_address_update", "confirm", "address_update",
                            details=fields, warm=warm)
        return Proposal(lang, "address", kind="address_update", details=fields)
    return Proposal(lang, kind if kind in {"slot", "address"} else "redirect")


ISO_DATE = r"\b\d{4}-\d\d-\d\d\b"


def safe_text(text, case):
    """Store delivery chat, replacing potential contact and address fragments."""
    if normal(text) in YES:
        return text[:60]
    plain = re.sub(ISO_DATE, "", text)  # "2026-12-28 morning" is a slot, not a phone number
    if PRIVATE.search(plain) or PIN.search(plain) or re.search(ADDRESS, normal(text)):
        return "[private details withheld]"
    if case["reason"] == "ADDRESS_ISSUE" or case["kind"] == "address_update":
        return "[address reply withheld]"
    return re.sub(ISO_DATE + r"|\b\d{4,}\b", lambda m: m[0] if "-" in m[0] else "••••", text)[:500]
