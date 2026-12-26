# Offline evaluation · Dellivery v1.1

**300 of 300 known outcomes matched locally.** The replay used the fake TMS,
deterministic language rules and a fixed date. This measures the supplied
examples after development. It cannot predict hidden conversations, model
performance, real deliveries or the competition score. See the separate
[sandbox checks](sandbox.md) for real integration evidence.

The first v1 pass matched 253 cases. Corrections to address headings, colloquial
opt-outs and abusive language raised that to 269. All 31 prepaid examples were
held for manual help while the sandbox contract was unknown. After the official
v1.1 docs confirmed prepaid support, we added the real switch and the corresponding
fake outcome. Each prepaid example now requires a confirmed, verified action.
We kept the same scoring rule and never count a handoff as a completed switch.

| Customer language | Samples | Matches | Errors |
| --- | ---: | ---: | ---: |
| English | 94 | 94 | 0 |
| Hindi | 69 | 69 | 0 |
| Hinglish | 88 | 88 | 0 |
| Tamil | 49 | 49 | 0 |

| Failure reason | Samples | Matches | Errors |
| --- | ---: | ---: | ---: |
| Customer unreachable | 101 | 101 | 0 |
| Address issue | 70 | 70 | 0 |
| Later delivery requested | 47 | 47 | 0 |
| Customer refused | 45 | 45 | 0 |
| Cash not ready | 37 | 37 | 0 |

## Cost per rescued shipment

The same replay counts every customer message that would reach the model (the
deterministic rules call it for any turn with allowlisted delivery words) and
estimates its tokens from the exact request payload, at about four characters
per token.

| Item | Value |
| --- | --- |
| Model calls in 300 conversations | 217 |
| Input tokens, estimated | about 62,700 (schema and instructions dominate) |
| Output tokens, assumed | 30 per call |
| Price, Gemini 3.1 Flash-Lite paid Standard tier | $0.25 input, $1.50 output per 1M tokens (Google pricing page, 27 Dec 2026) |
| Total model cost, paid tier | $0.025 |
| Rescued shipments (re-attempt, address, prepaid) | 183 |
| **₹ per rescued shipment, paid tier** | **≈ ₹0.012** at an assumed ₹86 per USD |
| ₹ per rescued shipment, as deployed | ₹0 (Gemini free tier, Render and Neon free plans) |

A return costs the brand ₹150–200, so model cost is negligible. The real costs
are not in this number: desk time for handoffs, the re-attempt itself, and paid
hosting at scale. The free tier may use inputs to improve Google products, which
is why only allowlisted words are sent. Change the rate with `--inr-per-usd`.

## How to reproduce

Use the [README commands](../README.md#verify). The attached ZIP and the
[official v1.1 archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip) had the same SHA-256 digest
`29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`.
The README changed. The client brief, kickoff and both JSONL files were
byte-identical to v1. No downloaded fixtures or labels ship with the app.

[The runner](../tools/evaluate.py) gives each sample a separate synthetic tenant
and one shipment with that reason. It passes only the customer's turns through
the same service used for web and evaluator calls. It starts in English, freezes
the date at Monday 21 December 2026 to make relative slots eligible, and disables
external inference. PostgreSQL timers are advanced directly for no-reply cases.
The runner reads expected outcomes after replay. It reports aggregate errors by
language, reason and action, with IDs and differences for failures.

- The 97 re-attempts require a verified fake write, correct day offset and slot.
  The 55 address updates require matching house line, landmark, pincode and,
  where specified, a prompt rejecting the earlier invalid pincode. All 26 returns
  and 31 prepaid switches require a verified fake write.
- The remaining matches comprise 21 one-reminder handoffs, 15 opt-outs, 20 polite
  closures, 18 redirects and 17 refusals to make a commercial promise.
- The opt-out samples expect "confirm opt-out once, send nothing more". The
  runner requires the recorded opt-out and exactly one acknowledgement message.
  It does not grade every word of the expected behaviour.
- The stored final language matched 264/264 conversations with ordinary replies,
  excluding 21 nonresponders and 15 opt-outs. This checks the final language
  selection only. It cannot establish fluency or turn-by-turn language accuracy.

## Independent stress tests

[49 synthetic evaluator conversations](../tests/test_stress.py) exercise both
public JSON contracts with disposable PostgreSQL and a fake TMS. The first run
failed 25 cases. After fixes all 49 passed. These are regression cases developed
here. The organisers’ hidden tests are unavailable.

| Check | Cases | Expected proof |
| --- | ---: | --- |
| Negation, ambiguity and unsupported time changes | 23 | A later yes cannot approve a stale booking |
| Opt-out wording across four languages | 7 | One acknowledgement, then silent; reminder cancelled, no model or return |
| Split requests, language changes and duplicate confirmations | 5 | Latest slot booked once |
| Payment and contact secrets | 5 | Withheld in history, no switch |
| Simulated plausible but invented model output | 5 | No inferred booking from uncertain words |
| PIN corrections | 4 | Original house and landmark survive |

The timeout, quota and malformed-response tests in [test_gemini.py](../tests/test_gemini.py)
use simulated responses. Run the [Gemini probe](../README.md#test-gemini-from-your-laptop)
to test an actual key. Neither local stress results nor the supplied pilot replay
measure hosted model performance.

## Additional evidence

The independent feed check processed 2,000 events in 40 fake pages. It stopped
at 1,500 rows in the first minute, waited for budget, resumed from PostgreSQL and
compared all IDs, AWBs and reasons with the input. No gold data is involved.

The browser smoke ran headless Chromium at 390×780 for customer chat, 1320×890
for operations and 360×760 for mobile operations. It covered takeover, a customer
confirmation while owned, an operator message, release, a fresh proposal and
one verified re-attempt out of five contacted shipments.

These checks say nothing about actual delivery rate, saved freight, cost per
rescue, live API compatibility or the competition score. Cost reporting needs
actual model, hosting and desk costs plus measured successful deliveries.
