"""Per-brand policy: tone, allowed actions and languages, enforced on the server."""
import json

import pytest

from rescue.brands import load
from rescue.copy import TEXT
from rescue.tms import Event
from rescue.web import quick_replies

ROOT = "/api/eval/conversations"


def chat(client, service, reason, brand, preferred="en", awb="parcel"):
    service.tms.events["alpha"] = [Event("n-" + awb, awb, reason, preferred, brand=brand)]
    start = client.post(ROOT, json={"awb": awb, "tms_api_key": "local-alpha"}).json()
    url = f"{ROOT}/{start['conversation_id']}/messages"
    return start["messages"][0]["text"], lambda text: [m["text"] for m in client.post(url, json={"text": text}).json()["messages"]]


def case(service):
    with service.connect() as db:
        return db.execute("SELECT * FROM conversations").fetchone()


def test_tone_follows_the_brand_and_unknown_brands_get_the_default(client, service):
    assert chat(client, service, "CUSTOMER_NOT_REACHABLE", "Bombay Shaving Co")[0].startswith(
        "Bombay Shaving Co delivery support. We couldn't reach you")
    assert chat(client, service, "CUSTOMER_NOT_REACHABLE", "Some New Brand", awb="other")[0].startswith("Hi from Some New Brand!")


def test_a_forbidden_action_goes_to_the_desk_and_is_never_written(client, service):
    opening, turn = chat(client, service, "CUSTOMER_REFUSED", "Wakefit")
    assert "Return it" not in [label for label, _ in quick_replies(case(service), service.clock())]
    assert turn("return it") == [TEXT["not_allowed"][0]]
    assert turn("yes") == []
    assert case(service)["phase"] == "handoff" and not service.tms.actions


def test_replies_stay_in_the_brands_languages(client, service):
    opening, turn = chat(client, service, "CUSTOMER_NOT_REACHABLE", "Plum", preferred="ta")
    assert opening.startswith("Hi from Plum! We couldn't reach you")  # Tamil is not offered by Plum
    reply, = turn("நாளை காலை")
    assert reply.startswith("Re-attempt on 2026-12-22 morning")
    assert case(service)["language"] == "en"
    reply, = turn("kal subah")
    assert case(service)["language"] == "hinglish" and "2026-12-22" in reply


@pytest.mark.parametrize("bad", [{"tone": "rude"}, {"actions": ["refund"]}, {"languages": ["fr"]},
                                 {"languages": []}])
def test_invalid_brand_policy_fails_at_startup(tmp_path, bad):
    path = tmp_path / "brands.json"
    default = {"tone": "friendly", "actions": ["rto"], "languages": ["en"]}
    path.write_text(json.dumps({"default": default, "brands": {"X": bad}}))
    with pytest.raises(ValueError):
        load(path)


def test_cost_per_rescue_counts_only_kept_parcels():
    from collections import Counter

    from tools import evaluate
    evaluate.calls[:] = [1_000_000.0]  # one call of one million input tokens
    report = evaluate.cost(Counter(reattempt=1, address_update=1, rto=5, opt_out=3), inr_per_usd=100)
    assert report["rescued"] == 2  # returns and opt-outs are not rescues
    expected_usd = 0.25 + 30 * 1.50 / 1e6
    assert report["usd_paid_tier"] == round(expected_usd, 6)
    assert report["inr_per_rescue_paid_tier"] == round(expected_usd * 100 / 2, 4)
    evaluate.calls.clear()
