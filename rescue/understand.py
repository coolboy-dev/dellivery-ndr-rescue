"""Language and intent extraction, never a write decision."""
import re
from datetime import date, timedelta

from .model import suggest
from .slots import eligible

YES = {"yes", "yes please", "yes correct", "confirm", "confirmed", "yes confirm",
       "haan", "ha", "haan sahi hai", "हाँ", "हां", "हाँ सही है", "हां सही है",
       "ஆம்", "ஆம் சரி", "சரி"}
STOP = re.compile(
    r"^(?:please )?(?:stop|unsubscribe|opt out|मैसेज बंद करें|संदेश बंद करें|நிறுத்து)(?:[\s?;:–-].*)?$"
    r"|^(?:message|sms|msg)(?: bhejna)? band (?:karo|kijiye)$"
)
DAYS = {
    0: ("today", "aaj", "आज", "இன்று"),
    1: ("tomorrow", "kal", "कल", "நாளை"),
    2: ("day after tomorrow", "parso", "parson", "परसों", "நாளை மறுநாள்"),
    3: ("in three days", "in 3 days", "तीन दिन बाद", "மூன்று நாட்களில்"),
}
SLOTS = {
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "dopahr", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "sham", "शाम", "மாலை"),
}
PIN = re.compile(r"(?<!\d)[0-9]{5,7}(?!\d)")
PRIVATE = re.compile(r"(?:\d[ -]?){8,}|@|https?://|\b(?:otp|cvv|password|upi pin|card number|api.key)\b", re.I)
ABUSE = r"idiot|useless|stupid|go to hell|pagal|bekaar|bekar|बेकार|परेशान मत|பயனற்ற|தொல்லை|shut up|fuck"
PROMISE = r"discount|refund|free delivery|छूट|रिफंड|தள்ளுபடி|பணம் திரும்ப"
RETURN = (r"\b(?:return|cancel|refuse|refused|reject|wapas|vaapas)\b|never ordered|did(?:n't| not) order|"
          r"don['’]t want|do not want|not ordered|nahi chahiye|order (?:hi )?nahi|"
          r"रद्द|वापस|नहीं चाहिए|ऑर्डर नहीं|ரத்து|ஆர்டர் செய்யவில்லை|திருப்பி|வேண்டாம்")
PREPAID = r"prepaid|\bupi\b|pay online|online pay(?:ment)?|ऑनलाइन|ஆன்லைனில்"
UNCLEAR = (r"maybe|perhaps|\bnoon\b|not sure|instead of|\bor\b|don't (?:want to )?(?:cancel|return|deliver)|"
           r"do not (?:want to )?(?:cancel|return|deliver)|not (?:today|tomorrow|now)|no thanks|शायद|வேண்டாமா")
ADDRESS = r"address|landmark|pincode|pin code|पता|पिनकोड|முகவரி|பின்கோடு|near |ke paas|के पास|அருகில்"


def normal(text):
    return " ".join(re.sub(r"[,!.।]+", " ", text.casefold()).split())


def language(words, previous):
    if re.search("[\u0b80-\u0bff]", words):
        return "ta"
    if re.search("[\u0900-\u097f]", words):
        return "hi"
    if re.search(r"\b(haan|nahi|hai|bhaiya|aaj|kal|ghar|parso|shaam|sham|subah|dopahar|bhej|karo|chahiye|kya|lunga|kaun|galat|tha|paas|bekaar|bekar|tum|khao|mat|batao|accha|achha|sakta|hoon)\b", words):
        return "hinglish"
    if words in YES or not re.search("[a-z]", words):
        return previous
    return "en"


def extract_slot(words, today):
    days = []
    for number in (2, 3, 1, 0):
        for term in DAYS[number]:
            if f" {term} " in f" {words} ":
                days.append(today + timedelta(days=number))
                words = words.replace(term, " ")
    for raw in re.findall(r"\b\d{4}-\d\d-\d\d\b", words):
        try:
            days.append(date.fromisoformat(raw))
        except ValueError:
            return None, None, True
    slots = [slot for slot, names in SLOTS.items()
             if any(f" {name} " in f" {words} " for name in names)]
    if len(days) > 1 or len(slots) > 1 or (days and not eligible(days[0], today)):
        return None, None, True
    return next(iter(days), None), next(iter(slots), None), False


def classify(words, today):
    if re.search(ABUSE, words):
        return "close", None, None
    if re.search(PROMISE, words):
        return "no_promise", None, None
    if words in {"no", "nahi", "नहीं", "இல்லை", "no thanks"}:
        return "decline", None, None
    if re.search(UNCLEAR, words):
        return "redirect", None, None
    day, slot, invalid = extract_slot(words, today)
    intents = [name for name, pattern in (("rto", RETURN), ("prepaid", PREPAID),
               ("address_update", ADDRESS)) if re.search(pattern, words)]
    if len(intents) > 1 or (intents and slot):
        return "redirect", None, None
    if intents:
        return intents[0], None, None
    if invalid:
        return "slot", None, None
    if slot or (day and (len(words.split()) <= 3 or "deliver" in words)):
        return "reattempt", day, slot
    return "redirect", None, None


def interpret(text, previous, today):
    words = normal(text)
    lang = language(words, previous)
    kind, day, slot = classify(words, today)
    hint = None if kind in {"close", "no_promise", "decline"} else suggest(words)
    if hint:
        if lang == "en" and hint.language in {"en", "hinglish"}:
            lang = hint.language
        # Only suggest a candidate. No model intent can confirm or authorize it.
        if kind == "redirect" and not re.search(UNCLEAR, words):
            if hint.topic == "slot" and hint.slot and hint.offset is not None:
                proposed = today + timedelta(days=hint.offset)
                if eligible(proposed, today):
                    kind, day, slot = "reattempt", proposed, hint.slot
            elif hint.topic == "address":
                kind = "address"
    return lang, kind, day, slot, bool(hint and hint.tone == "thanks")


def address_parts(text, prior):
    """Keep the minimum write fields. A new house line clears stale landmarks."""
    parts = dict(prior)
    pins = PIN.findall(text)
    if pins:
        parts["pincode"] = pins[0] if len(pins) == 1 else ""
    line = PIN.sub("", text)
    line = re.sub(r"\b(?:pin(?:\s*code)?|पिनकोड|பின்கோடு)\b", "", line, flags=re.I)
    # Remove conversational prefixes without splitting house abbreviations like "No. 8".
    line = re.sub(r"^(?:[^.।\d]*[.।]\s*)(?=\D*\d)", "", line.strip(" .।")).strip(" ,:")
    line = re.sub(r"^(?:it is|my address is|(?:full |new |delivery |corrected )?address|house number)[: ]+", "", line, flags=re.I)
    fields = re.split(r"(?:\bnear\b|\blandmark\b)[: ]*", line, maxsplit=1, flags=re.I)
    if len(fields) == 1 and re.search(r"ke paas|के पास|அருகில்", line, re.I):
        fields = re.split(r"ke paas|के पास|அருகில்", line, flags=re.I)[0].rsplit(",", 1)
    house = fields[0].strip(" ,:")
    if re.search("[0-9]", house) and len(house) <= 160:
        parts = {"line1": house, "pincode": parts.get("pincode", "")}
    if len(fields) == 2 and 2 <= len(fields[1].strip(" ,:")) <= 80:
        parts["landmark"] = fields[1].strip(" ,:")
    return parts
