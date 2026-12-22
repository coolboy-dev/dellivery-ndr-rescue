"""Four synthetic model probes. No database, TMS requests or fallback scoring."""
import os
from time import monotonic

from dotenv import load_dotenv

from rescue.model import suggest

CASES = (
    ("en", "tomorrow morning", "morning"),
    ("hi", "कल शाम", "evening"),
    ("hinglish", "kal dopahar", "afternoon"),
    ("ta", "நாளை காலை", "morning"),
)


def main():
    load_dotenv(".env", interpolate=False)
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise SystemExit("Set GEMINI_API_KEY in .env or the environment first.")
    errors = 0
    for language, text, slot in CASES:
        started = monotonic()
        hint = suggest(text)
        if not hint:
            raise SystemExit(f"{language}: no valid Gemini hint. Check key, quota, model and network.")
        match = (hint.language, hint.topic, hint.slot, hint.offset) == (language, "slot", slot, 1)
        errors += int(not match)
        print(language, "pass" if match else "mismatch", f"{monotonic() - started:.2f}s")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
