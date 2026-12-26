# Practice round · explain it without reading code

Use this sheet for the questions after the [20-minute demo](walkthrough.md).
Cover the answers, say each one aloud, then point to evidence. All examples
below use fictional shipments and a simulated TMS.

## Ops head role-play · 60 seconds

**“The customer asked for evening. Our rider went in the morning. Are you
going to send another rider?”**

> I’m sorry we sent the rider at the wrong time. I’ll check what the customer
> confirmed and what the courier received before anyone schedules another run.
> The timeline gives me the proposal, confirmation time and action ID. I’ll
> compare those with the shipment’s next attempt and the courier’s actual scan.
> If the TMS has a different slot, I’ll keep the case with the desk. Our
> recheck reads the existing booking and cannot send a rider. If we already
> verified the wrong booking, this app can’t undo it. We need dispatch to
> correct it through the authorised process and confirm a new time with the
> customer, respecting any opt-out. I’ll check other cases with the same
> pattern, add a regression test and report back with the number affected.

| What the evidence shows | Next step |
| --- | --- |
| The bot proposed morning after the customer said evening | Inspect the language parser and previous proposal. Reproduce with a synthetic turn. |
| The customer confirmed evening but TMS shows morning | Keep the write unverified. Take over the review case, recheck and escalate the mismatch. |
| The TMS shows evening and the rider arrived in the morning | Ask dispatch for the actual scan and routing record. The pilot lacks that evidence. |
| The POST timed out and TMS shows precisely one matching event and slot | Mark verified. A second write would risk a second courier run. |

Run the fault drill with
`python -m pytest -q tests/test_sandbox.py -k retry_only_after`.
Explain the five outcomes. A lost response and an error after commit each
produce one write. An error before commit allows a second send only after
an unchanged read, using the original key. Wrong and unreadable results both
produce a hold message, a desk review case and no booking claim.

## Quick questions

**“What did the model decide?”** It sees only recognised delivery terms.
It can propose a structured hint and a tone. The server checks eligibility,
asks the customer and performs all writes. An unavailable model falls back
to rules. Show the separate Gemini probe result only if you ran it.

**“What did your own tests catch?”** A Tamil message asking us to stop could
previously enter return confirmation. That made a later yes dangerous. Send
`return the parcel`, then `செய்தி அனுப்ப வேண்டாம்`, then `yes` on a fresh case.
The opt-out gets one acknowledgement and the final yes gets nothing. The only upstream action is opt-out.
Point to [the regression test](../tests/test_stress.py).

**“Why did the agent miss a reminder?”** An accepted reply cancels it.
Otherwise a database row records when it is due. Two workers cannot claim
the same row. On the free hosting plan the app may be asleep, so the due
time survives but delivery can be late. An always-on worker is a later
decision if the pilot requires a guaranteed time.

**“How many did you actually rescue?”** For five contacted shipments with
two verified bookings, the console shows 40% booked. If only one re-attempt
has happened and it succeeded, first re-attempt success is 1/1, with one
booking pending. Show those counts and the tiny sample size. The console
has no delivery scans. For weekly RTO use confirmed returns divided by all
pilot COD dispatches in the same mature cohort and show the NDR subset
separately. Ask ops what the historical 31% used as its denominator.

**“Would you claim ₹200 saved on each booking?”** No. A booked parcel can
still return. Measure incremental deliveries against comparable cohorts and
subtract model, hosting, desk and re-attempt costs before claiming savings.

**“What would you cut first?”** Keep verified writes, opt-out, desk control
and an audit trail. Voice adds a second channel and consent obligations.
Payments stay with the TMS. Brand-specific settings need evidence of different
policies. The remaining integration gap is a source of actual delivery outcomes.
