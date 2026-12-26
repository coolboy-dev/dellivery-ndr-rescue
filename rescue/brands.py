"""Per-brand policy (G2): greeting tone, actions the bot may confirm, reply languages."""
import json
from pathlib import Path

from .copy import LANGS

ACTIONS = ("reattempt", "address_update", "prepaid", "rto")
TONES = ("friendly", "formal")


def load(path=Path(__file__).with_name("brands.json")):
    raw = json.loads(path.read_text())
    policies = {name: {**raw["default"], **rules} for name, rules in raw["brands"].items()}
    policies[None] = dict(raw["default"])
    for name, rules in policies.items():  # fail at startup, never mid-conversation
        if (rules["tone"] not in TONES or not rules["languages"]
                or not set(rules["actions"]) <= set(ACTIONS) or not set(rules["languages"]) <= set(LANGS)):
            raise ValueError(f"Invalid brand policy for {name!r}")
    return policies


POLICIES = load()


def policy(brand):
    return POLICIES.get(brand, POLICIES[None])


def language_for(brand, wanted, fallback=None):
    allowed = policy(brand)["languages"]
    if wanted in allowed:
        return wanted
    return fallback if fallback in allowed else allowed[0]
