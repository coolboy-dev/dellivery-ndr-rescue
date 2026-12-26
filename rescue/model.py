"""Optional structured language hints. Raw text never crosses this boundary."""
import os
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict


class Hint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    language: Literal["en", "hi", "hinglish", "ta"]
    topic: Literal["slot", "address", "return", "prepaid", "unclear"]
    offset: Literal[0, 1, 2, 3] | None
    slot: Literal["morning", "afternoon", "evening"] | None
    tone: Literal["thanks", "direct"]


# A positive list prevents sending unknown names, numbers, streets or instructions.
TERMS = frozenset("""
today tomorrow day after in three days morning afternoon evening early late later am pm
delivery deliver reschedule send come again address change return cancel ordered
prepaid cash online pay not never no please want need yes wrong mistake missed
aaj kal parso parson subah dopahar shaam sham ghar nahi chahiye bhejo karo haan
आज कल परसों सुबह दोपहर शाम पता गलत वापस नहीं चाहिए रद्द हाँ ऑनलाइन
இன்று நாளை மறுநாள் காலை மதியம் மாலை முகவரி தவறு திருப்பி வேண்டாம் ஆன்லைனில்
""".split())


def approved_words(text):
    return " ".join(w for w in text.casefold().split() if w in TERMS)[:240]


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"


def build_payload(words, model):
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": (
                "Classify filtered delivery terms. Latin-script Hindi is hinglish, "
                "Devanagari is hi, Tamil is ta. For a delivery time use topic slot. "
                "Day offset is 0 today, 1 tomorrow, 2 the day after, 3 in three days. "
                "Use null for missing or ambiguous fields. Pick a tone, never act.")},
            {"role": "user", "content": words},
        ],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "delivery_hint", "strict": True, "schema": Hint.model_json_schema()
        }},
    }


def request_hint(words, *, key, url, model):
    payload = build_payload(words, model)
    if url == OPENAI_URL:
        payload["store"] = False
    response = httpx.post(url, timeout=4, headers={"Authorization": f"Bearer {key}"}, json=payload)
    response.raise_for_status()
    return Hint.model_validate_json(response.json()["choices"][0]["message"]["content"])


def suggest(text):
    words = approved_words(text)
    if not words:
        return None
    gemini = os.getenv("GEMINI_API_KEY", "").strip()
    try:
        if gemini:
            model = os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite"
            return request_hint(words, key=gemini, url=GEMINI_URL, model=model)
        key, model = os.getenv("OPENAI_API_KEY"), os.getenv("NDR_MODEL")
        if key and model:
            return request_hint(words, key=key, url=OPENAI_URL, model=model)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        # Never forward a failed request to a second provider or log its body.
        return None
    return None
