# Offline evaluation · Dellivery v1

**269 of 300 outcome matches (89.7%).** All 31 mismatches were requests to
switch to prepaid. The app recorded each confirmed request for the desk. It
executed no payment action. Giving those requests credit for a switch would
misrepresent what happened.

These are development results on known samples. We read the examples, replayed
them and improved the parser. The first pass matched 253. Corrections included
stripping address headings, recognizing colloquial opt-outs and handling abusive
replies. The first improved run still redirected eight Hinglish payment requests.
A further correction routed all 31 to the desk. The strict match count stayed
at 269. An independent evaluation could differ.

| Customer language | Samples | Matches | Errors |
| --- | ---: | ---: | ---: |
| English | 94 | 85 | 9 |
| Hindi | 69 | 61 | 8 |
| Hinglish | 88 | 77 | 11 |
| Tamil | 49 | 46 | 3 |

| Failure reason | Samples | Matches | Errors |
| --- | ---: | ---: | ---: |
| Customer unreachable | 101 | 101 | 0 |
| Address issue | 70 | 70 | 0 |
| Later delivery requested | 47 | 47 | 0 |
| Customer refused | 45 | 45 | 0 |
| Cash not ready | 37 | 6 | 31 |

## How to reproduce

Use the [README commands](../README.md#verify). The [official archive](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1)
was verified against its GitHub SHA-256 digest
`99d973cbcc404796a2636d401522fd0c63b104ad7c20dac363042fd61349bcd2`.
No downloaded fixtures or labels ship with the app.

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
  require a verified fake write.
- The remaining matches comprise 21 one-reminder handoffs, 15 opt-outs, 20 polite
  closures, 18 redirects and 17 refusals to make a commercial promise.
- The opt-out samples ask for a one-time acknowledgement. The brief and user
  require immediate silence. The runner scores the recorded opt-out and silence.
  It does not grade every word of the expected behaviour.
- The stored final language matched 264/264 conversations with ordinary replies,
  excluding 21 nonresponders and 15 opt-outs. This checks the final language
  selection only. It cannot establish fluency or turn-by-turn language accuracy.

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
