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
today tomorrow day after in three days morning afternoon evening early later am pm
delivery deliver reschedule send come again address change return cancel ordered
prepaid cash online pay not never no please want need yes wrong mistake missed
aaj kal parso parson subah dopahar shaam sham ghar nahi chahiye bhejo karo haan
आज कल परसों सुबह दोपहर शाम पता गलत वापस नहीं चाहिए रद्द हाँ ऑनलाइन
இன்று நாளை மறுநாள் காலை மதியம் மாலை முகவரி தவறு திருப்பி வேண்டாம் ஆன்லைனில்
""".split())


def approved_words(text):
    return " ".join(w for w in text.casefold().split() if w in TERMS)[:240]


def suggest(text):
    words = approved_words(text)
    key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("NDR_MODEL")
    if not words or not key or not model:
        return None
    try:
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            timeout=4, headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model, "store": False,
                "messages": [
                    {"role": "system", "content": (
                        "Classify filtered delivery terms. Extract days from today and slot only "
                        "if explicit. Use null for missing or ambiguous fields. Choose a brief "
                        "acknowledgement or direct wording. Never perform an action.")},
                    {"role": "user", "content": words},
                ],
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": "delivery_hint", "strict": True, "schema": Hint.model_json_schema()
                }},
            },
        )
        response.raise_for_status()
        return Hint.model_validate_json(response.json()["choices"][0]["message"]["content"])
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None
