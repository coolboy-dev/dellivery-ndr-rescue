# Offline evaluation · Dellivery v1.1

All 300 known outcomes matched locally. The replay ran against the fake TMS, with the rule-based language handling and a fixed date. It measures the examples we were given, after building against them, so it can't predict the hidden conversations, a model's accuracy, real deliveries or the competition score. The [sandbox checks](sandbox.md) are the evidence for the real integration.

The first pass on v1 matched 253 cases. Fixing address headings, casual ways of opting out and abusive language took it to 269. While the sandbox contract was unclear, all 31 prepaid examples went to the desk. Once the official v1.1 docs confirmed prepaid support, I added the real switch and the matching fake outcome, and now each prepaid example needs a confirmed, verified action. The scoring rule stayed the same, and a handoff never counts as a completed switch.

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

The same replay counts every customer message that would reach the model (the rules call it for any turn that contains allowlisted delivery words). It estimates the tokens from the exact request it would send, at about four characters per token.

| Item | Value |
| --- | --- |
| Model calls in 300 conversations | 217 |
| Input tokens, estimated | about 62,700 (schema and instructions dominate) |
| Output tokens, assumed | 30 per call |
| Price, Gemini 3.1 Flash-Lite paid Standard tier | $0.25 input, $1.50 output per 1M tokens (Google pricing page, 27 Dec 2026) |
| Total model cost, paid tier | $0.025 |
| Rescued shipments (re-attempt, address, prepaid) | 183 |
| ₹ per rescued shipment, paid tier | about ₹0.012, at an assumed ₹86 per USD |
| ₹ per rescued shipment, as deployed | ₹0 (Gemini free tier, Render and Neon free plans) |

A return costs the brand ₹150 to ₹200, so the model cost hardly matters. The costs that do matter aren't in this number: desk time for handoffs, the re-attempt itself and paid hosting at scale. Google may use free-tier inputs to improve its products, which is one more reason only allowlisted words are sent. Change the exchange rate with `--inr-per-usd`.

## How to reproduce

Use the [README commands](../README.md#verify). The attached ZIP and the [official v1.1 archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip) have the same SHA-256 digest, `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`. Compared with v1, only the README changed; the client brief, the kickoff and both JSONL files are byte for byte the same. None of the downloaded fixtures or labels ship with the app.

[The runner](../tools/evaluate.py) gives each sample its own made-up tenant and one shipment with that sample's reason. It sends only the customer's turns, through the same service the web chat and the evaluator routes use. Each conversation starts in English, the date is frozen at Monday 21 December 2026 so relative slots like "tomorrow" are allowed, and outside models are off. For no-reply cases the runner moves the PostgreSQL timers forward itself. It only reads the expected outcomes after the replay is done, then reports errors by language, reason and action, with the ID and the difference for each failure.

- The 97 re-attempts need a verified fake write with the right day and slot. The 55 address updates need the house line, landmark and pincode to match and, where the sample says so, a message rejecting the earlier invalid pincode. All 26 returns and 31 prepaid switches need a verified fake write.
- The rest are 21 handoffs after one reminder, 15 opt-outs, 20 polite closures, 18 redirects and 17 refusals to make a commercial promise.
- The opt-out samples expect "confirm opt-out once, send nothing more". The runner checks that the opt-out was recorded and that exactly one acknowledgement went out. It doesn't grade the wording.
- The final stored language matched in 264 of 264 conversations with normal replies (leaving out the 21 that never replied and the 15 opt-outs). That only checks which language the case ended in. It says nothing about fluency or whether each turn was in the right language.

## Independent stress tests

[49 made-up evaluator conversations](../tests/test_stress.py) run through both public JSON routes, with a throwaway PostgreSQL and a fake TMS. The first run failed 25 of them, and all 49 pass after the fixes. I wrote these cases myself; I don't have the organisers' hidden tests.

| Check | Cases | Expected proof |
| --- | ---: | --- |
| Negation, ambiguity and unsupported time changes | 23 | A later yes cannot approve a stale booking |
| Opt-out wording across four languages | 7 | One acknowledgement, then silent; reminder cancelled, no model or return |
| Split requests, language changes and duplicate confirmations | 5 | Latest slot booked once |
| Payment and contact secrets | 5 | Withheld in history, no switch |
| Simulated plausible but invented model output | 5 | No inferred booking from uncertain words |
| PIN corrections | 4 | Original house and landmark survive |

The timeout, quota and bad-response tests in [test_gemini.py](../tests/test_gemini.py) use fake responses. To test a real key, run the [Gemini smoke test](../README.md#test-gemini-from-your-laptop). Neither the stress tests nor the pilot replay measure how the hosted model performs.

## Additional evidence

The separate feed check read 2,000 events across 40 fake pages. It stopped at 1,500 rows in the first minute, waited for the rate budget, carried on from the checkpoint in PostgreSQL, and compared every ID, AWB and reason with the input. It uses no gold labels.

The browser smoke test ran headless Chromium at 390×780 for the customer chat, 1320×890 for the desk and 360×760 for the desk on a phone. It covered a takeover, a customer confirming while the desk owned the case, a desk message, handing back, a new proposal, and one verified re-attempt out of five contacted shipments.

None of this measures the real delivery rate, freight saved or the competition score. The cost figure above covers the model only. A full cost per delivery needs the real model, hosting and desk costs and the number of parcels actually delivered.
