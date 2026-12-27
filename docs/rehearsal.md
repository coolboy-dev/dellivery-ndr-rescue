# Practice round · explain it without reading code

This sheet is for the questions after the [20-minute demo](walkthrough.md). Cover the answers, say each one out loud, then point to the evidence. Every example uses made-up shipments and the simulated TMS.

## Ops head role-play · 60 seconds

"The customer asked for evening. Our rider went in the morning. Are you going to send another rider?"

> I'm sorry we sent the rider at the wrong time. I'll check what the customer
> confirmed and what the courier received before anyone schedules another run.
> The timeline gives me the proposal, confirmation time and action ID. I'll
> compare those with the shipment's next attempt and the courier's actual scan.
> If the TMS has a different slot, I'll keep the case with the desk. Our
> recheck reads the existing booking and cannot send a rider. If we already
> verified the wrong booking, this app can't undo it. We need dispatch to
> correct it through the authorised process and confirm a new time with the
> customer, respecting any opt-out. I'll check other cases with the same
> pattern, add a regression test and report back with the number affected.

| What the evidence shows | Next step |
| --- | --- |
| The bot proposed morning after the customer said evening | Inspect the language parser and previous proposal. Reproduce with a synthetic turn. |
| The customer confirmed evening but TMS shows morning | Keep the write unverified. Take over the review case, recheck and escalate the mismatch. |
| The TMS shows evening and the rider arrived in the morning | Ask dispatch for the actual scan and routing record. The pilot lacks that evidence. |
| The POST timed out and TMS shows precisely one matching event and slot | Mark verified. A second write would risk a second courier run. |

Run the fault drill with `python -m pytest -q tests/test_sandbox.py -k retry_only_after` and explain its five outcomes. A lost response gives one write, and so does an error after the TMS committed. An error before the commit allows a second send, but only after a read shows nothing changed, and it reuses the original key. A wrong result and an unreadable one both end the same way: the customer is asked to wait, the desk gets a review case, and the bot never says it's booked.

## Quick questions

"What did the model decide?" It only sees recognised delivery words, and it can suggest a structured hint and a tone. The server checks whether the slot is allowed, asks the customer and does every write. If the model is down, the rules carry on alone. Only show the Gemini smoke test result if you actually ran it.

"What did your own tests catch?" A Tamil message asking us to stop used to be read as part of confirming a return, so a yes after it could have sent the parcel back. On a fresh case, send `return the parcel`, then `செய்தி அனுப்ப வேண்டாம்`, then `yes`. The opt-out gets one acknowledgement, the final yes gets nothing, and the only thing written to the TMS is the opt-out. Point to [the regression test](../tests/test_stress.py).

"Why did the agent miss a reminder?" A reply from the customer cancels it. Otherwise a database row records when it's due, and two workers can't both claim it. On the free hosting plan the app may be asleep, so the due time is kept but the reminder can go out late. If the pilot needs reminders on time, that means paying for an always-on worker later.

"How many did you actually rescue?" With five contacted shipments and two verified bookings, the console shows 40% booked. If only one re-attempt has happened and it worked, first re-attempt success is 1 out of 1, with one booking still waiting. Show those counts and say how small the sample is. The console has no delivery scans. For weekly RTO, divide confirmed returns by all pilot COD dispatches in the same cohort once it's old enough, and show the NDR-only number next to it. Ask ops what the historical 31% was divided by.

"Would you claim ₹200 saved on each booking?" No. A booked parcel can still come back. Measure the extra deliveries against similar cohorts, then subtract model, hosting, desk and re-attempt costs before claiming any saving.

"What would you cut first?" I'd keep verified writes, opt-out, desk control and the audit trail. Voice adds a second channel and more consent rules, so it goes first. Payments stay with the TMS. The brand rules in brands.json are examples until each brand gives its real policy. The biggest missing piece of the integration is a feed of actual delivery outcomes.
