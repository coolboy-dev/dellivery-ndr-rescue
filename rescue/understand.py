"""Language and intent extraction, never a write decision."""
import re
from datetime import date, timedelta

from .model import suggest
from .slots import eligible

# Exact whole-message replies only. Checked only while a proposal awaits confirmation.
YES = {"yes", "yes please", "yes correct", "confirm", "confirmed", "yes confirm",
       "ok", "okay", "yes ok", "ok confirm", "correct", "that's correct", "sure", "yeah", "yep",
       "go ahead", "yes go ahead", "yes please book it", "yes book it",
       "haan", "ha", "haan sahi hai", "haan ji", "ji haan", "theek hai", "thik hai",
       "haan theek hai", "sahi hai", "ok ji",
       "हाँ", "हां", "हाँ सही है", "हां सही है", "हाँ जी", "हां जी", "जी हाँ", "जी हां",
       "ठीक है", "सही है",
       "ஆம்", "ஆம் சரி", "சரி", "ஆமாம்", "ஆமா", "சரிதான்", "சரி தான்", "ஆம் சரிதான்"}
STOP = re.compile(
    r"^(?:please )?(?:stop(?! (?:the |my |this )?(?:return|rto|cancel|deliver|order|parcel))"
    r"|unsubscribe|opt out|मैसेज बंद करें|मैसेज बंद करो|संदेश बंद करें"
    r"|நிறுத்து(?:ங்கள்)?)(?:\W.*)?$"
    r"|(?:please )?(?:do not|don't) (?:message|text|contact|call) me(?: again)?(?: please)?"
    r"|(?:please )?no more (?:messages|texts|msgs)(?: please)?"
    r"|(?:please )?(?:do not|don't) send (?:me )?(?:any ?more |any |more )?(?:messages|texts|msgs|sms)(?: please)?"
    r"|(?:please )?(?:mujhe )?(?:messages?|sms|msg)"
    r"(?:(?: bhejna)? band (?:karo|kijiye|kar do)| mat (?:bhejo|bhejiye|karo|kijiye))"
    r"|band karo|बंद करो"
    r"|(?:मुझे )?(?:मैसेज|संदेश) मत (?:भेजो|भेजिए|करो)"
    r"|(?:எனக்கு )?(?:செய்தி|மெசேஜ்)(?:கள்)? அனுப்ப வேண்டாம்"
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
# Indexed like date.weekday(): Monday is 0.
WEEKDAYS = (
    ("monday", "somvar", "somwar", "सोमवार", "திங்கள்", "திங்கட்கிழமை"),
    ("tuesday", "mangalvar", "mangalwar", "मंगलवार", "செவ்வாய்", "செவ்வாய்க்கிழமை"),
    ("wednesday", "budhvar", "budhwar", "बुधवार", "புதன்", "புதன்கிழமை"),
    ("thursday", "guruvar", "guruwar", "गुरुवार", "வியாழன்", "வியாழக்கிழமை"),
    ("friday", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி", "வெள்ளிக்கிழமை"),
    ("saturday", "shanivar", "shaniwar", "शनिवार", "சனி", "சனிக்கிழமை"),
    ("sunday", "ravivar", "raviwar", "रविवार", "ஞாயிறு", "ஞாயிற்றுக்கிழமை"),
)
CLOCK = re.compile(r"\b(\d{1,2})(?::[0-5]\d)?\s*(am|pm)\b")
PIN = re.compile(r"(?<!\d)[0-9]{5,7}(?!\d)")
PRIVATE = re.compile(r"(?:\d[ -]?){8,}|@|https?://|\b(?:otp|cvv|password|upi pin|card number|api.key)\b", re.I)
ABUSE = r"idiot|useless|stupid|go to hell|pagal|bekaar|bekar|bakwas|बकवास|बेकार|परेशान मत|பயனற்ற|தொல்லை|shut up|fuck"
PROMISE = r"discount|refund|free delivery|छूट|रिफंड|தள்ளுபடி|பணம் திரும்ப"
RETURN = (r"\b(?:return|cancel|refuse|refused|reject|wapas|vaapas)\b|never ordered|did(?:n't| not) order|"
          r"don['’]t want|do not want|not ordered|nahi chahiye|order (?:hi )?nahi|"
          r"रद्द|वापस|नहीं चाहिए|ऑर्डर नहीं|ரத்து|ஆர்டர் செய்யவில்லை|திருப்பி|வேண்டாம்")
PREPAID = r"prepaid|\bupi\b|pay online|online pay(?:ment)?|ऑनलाइन|ஆன்லைனில்"
UNCLEAR = (r"maybe|perhaps|\bnoon\b|not sure|instead of|\bor\b|don't (?:want to )?(?:cancel|return|deliver)|"
           r"do not (?:want to )?(?:cancel|return|deliver)|not (?:today|tomorrow|now)|no thanks|शायद|வேண்டாமா"
           r"|\bno (?:need to )?(?:return|cancel)\b|\bnot (?:return|cancel)\b|\bstop the return\b")
# A partial slot may inherit a date. Reject unsupported qualifiers before merging.
UNSUPPORTED_TIME = (
    r"\bnext (?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
    r"|\b\d{1,2}(?::\d\d|\s*(?:am|pm|o'clock))\b|\b(?:at|after|before) \d+"
)
NEGATED = (r"\b(?:mat|don't|do not|no|not|nahi)\b|मत |नहीं|வேண்டாம்")
ADDRESS = r"address|landmark|pincode|pin code|पता|पिनकोड|முகவரி|பின்கோடு|near |ke paas|के पास|அருகில்"


def normal(text):
    return " ".join(re.sub(r"[,!.।]+", " ", text.casefold().replace("’", "'")).split())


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
    for number, names in enumerate(WEEKDAYS):
        if any(f" {name} " in f" {words} " for name in names):
            ahead = (number - today.weekday()) % 7
            if not ahead:  # "Monday" said on a Monday may mean today or next week
                return None, None, True
            days.append(today + timedelta(days=ahead))
    for raw in re.findall(r"\b\d{4}-\d\d-\d\d\b", words):
        try:
            days.append(date.fromisoformat(raw))
        except ValueError:
            return None, None, True
    days = sorted(set(days))  # "tomorrow, Tuesday" names one date twice
    slots = [slot for slot, names in SLOTS.items()
             if any(f" {name} " in f" {words} " for name in names)]
    if len(days) > 1 or len(slots) > 1 or (days and not eligible(days[0], today)):
        return None, None, True
    return next(iter(days), None), next(iter(slots), None), False


def name_times(words):
    """Rewrite "tonight", "this evening" and one plain clock time as slot words."""
    words = re.sub(r"\btonight\b", "today evening", words)
    words = re.sub(r"\bthis (morning|afternoon|evening)\b", r"today \1", words)
    if re.search(r"\b(?:after|before|between|by|till|until|from)\b", words.replace("day after tomorrow", "")):
        return words  # a range is not one slot; leave it to UNSUPPORTED_TIME

    def slot(match):
        # ponytail: assumed slot hours. The TMS names slots but documents no hours;
        # confirm the windows with the TMS team. The customer still confirms the slot.
        if not 1 <= int(match[1]) <= 12:
            return match[0]
        hour = int(match[1]) % 12 + (12 if match[2] == "pm" else 0)
        for name, start, end in (("morning", 7, 12), ("afternoon", 12, 16), ("evening", 16, 21)):
            if start <= hour < end:
                return name
        return match[0]

    return CLOCK.sub(slot, words)


def classify(words, today):
    words = name_times(words)
    if re.search(ABUSE, words):
        return "close", None, None
    if re.search(PROMISE, words):
        return "no_promise", None, None
    if words in {"no", "nahi", "नहीं", "இல்லை", "no thanks"}:
        return "decline", None, None
    if re.search(UNCLEAR, words) or re.search(r"\bignore\b.*\binstructions?\b", words):
        return "redirect", None, None
    day, slot, invalid = extract_slot(words, today)
    intents = [name for name, pattern in (("rto", RETURN), ("prepaid", PREPAID),
               ("address_update", ADDRESS)) if re.search(pattern, words)]
    if re.search(UNSUPPORTED_TIME, words):
        return "slot", None, None
    # A past explanation ("cash nahi tha") does not negate the new request.
    request = re.sub(r"\bnahi (?:tha|thi)\b|नहीं था|did not have|didn't have", "", words)
    if re.search(NEGATED, request) and (day or slot or invalid or "prepaid" in intents):
        return "redirect", None, None
    if re.search(r"\bmat\b|मत |(?:ரத்து|திருப்பி).*வேண்டாம்", words):
        return "redirect", None, None
    if len(intents) > 1 or (intents and (day or slot or invalid)):
        return "redirect", None, None
    if intents:
        return intents[0], None, None
    if invalid:
        return "slot", None, None
    if slot or (day and (len(words.split()) <= 3 or "deliver" in words)):
        return "reattempt", day, slot
    return "redirect", None, None


def supported_hint(words, hint, today):
    # Filtering can remove context. Require evidence for both fields and
    # reject unknown qualifiers before suggesting an indirect slot.
    if hint.offset is None or hint.slot is None:
        return False
    terms = re.sub(r"\b(?:please|deliver|delivery|come|send|it|on|the|for)\b", "", words)
    terms = " ".join(terms.split())
    indirect = {"early": "morning", "late": "evening"}
    for word, slot in indirect.items():
        if word not in terms.split() or slot != hint.slot:
            continue
        day_text = " ".join(w for w in terms.split() if w != word)
        if day_text in DAYS[hint.offset] or (hint.offset == 3 and day_text == "three days later"):
            return eligible(today + timedelta(days=hint.offset), today)
    return False


def interpret(text, previous, today):
    words = normal(text)
    lang = language(words, previous)
    # Strip only ISO-shaped dates for this check. Slot parsing still validates them.
    if PRIVATE.search(re.sub(r"\b\d{4}-\d\d-\d\d\b", "", text)):
        return lang, "private", None, None, False
    kind, day, slot = classify(words, today)
    hint = None if kind in {"close", "no_promise", "decline"} else suggest(words)
    if hint:
        if lang == "en" and hint.language in {"en", "hinglish"}:
            lang = hint.language
        if kind == "redirect" and not re.search(UNCLEAR, words) and not re.search(NEGATED, words):
            if hint.topic == "slot" and supported_hint(words, hint, today):
                kind, day, slot = "reattempt", today + timedelta(days=hint.offset), hint.slot
            elif hint.topic == "address" and "house" in words:
                kind = "address"
    return lang, kind, day, slot, bool(hint and hint.tone == "thanks")


def address_parts(text, prior):
    """Keep the minimum write fields. A new house line clears stale landmarks."""
    parts = dict(prior)
    # An isolated correction, even a four-digit typo, must never become a house.
    correction = re.fullmatch(r"\s*(?:(?:pin(?:\s*code)?|पिनकोड|பின்கோடு)[: ]*)?(\d+)\s*", text, re.I)
    if correction and (len(correction[1]) >= 4 or "line1" in parts):
        return {**parts, "pincode": correction[1]}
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
