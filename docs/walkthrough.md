# A 20-minute walkthrough

Start a fresh `python -m rescue.dev` before the call. Keep the customer page and
authenticated ops console in adjacent tabs. Have the [test report](evaluation.md)
and [discovery note](discovery.md) open. Identify the demo as a simulation and keep the [sandbox evidence](sandbox.md) handy. Use
only evidence you can reproduce. Rehearse the [ops role-play and follow-up questions](rehearsal.md)
once with the answers covered. Keep the test command for the fault drill ready.

## 0–2 min · The client problem

“An NDR means the courier could not deliver. The phone desk reaches about 35%
and is often too late. A return to origin costs the brand ₹150–200 in freight.
The goal is a useful conversation before return, with one correct instruction
on the next courier run.”

The 18% first-attempt failure and 31% RTO figures have different, partly
unknown denominators. Read the actual client brief before quoting them.

## 2–6 min · Demonstrate the safe path

1. Select LOCAL-001. Explain the opening from the unreachable reason.
2. Send `tomorrow morning` on a non-Saturday. On Saturday use `day after tomorrow
   morning`. Check the absolute IST date. Show there is no confirmed TMS write.
3. Try `Friday evening` and then `yes`. Unsupported dates clear the old choice.
   Send the original eligible date again, change just the slot to `evening`
   and confirm with `yes`. Follow the customer turn, UUID,
   TMS verification and bot message in the ops timeline.
4. Point out why 20% is plausible with five contacted cases. One verified booking
   divided by five unique contacted shipments is a leading indicator. There is
   no delivery scan.

Show [api.py](../rescue/api.py) and [web.py](../rescue/web.py). Both call
[Rescue.turn](../rescue/service.py). The evaluator has no extra login. The
desk has separate credentials. Browser links use a different private UUID.

## 6–9 min · Why only one booking

Draw the order on paper. Lock the case → save the confirmed intent → commit →
send → read back → tell the customer. The first commit closes the gap where
a crash could lose the decision. A second confirmation sees the verifying phase.
The local UUID identifies what we intended. Only the TMS can show what it saved.

Show `test_lost_acknowledgement` and `test_recover_after_crash_never_writes`.
A lost response can mean the courier already received the job. The active turn only retries a transient write when a fresh sandbox read shows
an unchanged shipment. The same key and payload are reused once. The recovery
worker reads only, even after a crash before sending. That choice can leave a
valid request pending manual work. Duplicate courier runs carry the larger risk.

## 9–12 min · A wrong reschedule and recovery

**Before confirmation**, a new complete proposal replaces the old one.
An ambiguous response invalidates it. An expired date fails the second check.

**During write-back**, a mismatch between the confirmed evening and an upstream
morning leaves a review case. In **Needs desk**, inspect the original request,
action ID and timestamp. Take over to stop bot messages. Use **Recheck TMS** to
look for the exact intent again. A different booking stays unresolved.

**After a verified but mistaken booking**, acknowledge the discrepancy to ops.
Do not create a second run. The current app cannot reverse a verified booking.
The desk must use its authorized courier correction process, confirm the actual
outcome independently and document it in its operational record. Before a live
pilot, agree on the correction procedure, audit trail and customer consent.
Never promise a refund or an unsupported cancellation.

## 12–15 min · Language, privacy and handoff

Use LOCAL-002 with a fictional wrong PIN, then correct it. Point to
[understand.py](../rescue/understand.py), [dialogue.py](../rescue/dialogue.py)
and [model.py](../rescue/model.py). The local mode parses constrained requests.
With the Gemini flag and key, the optional model sees filtered vocabulary, proposes a structured hint and
selects approved phrasing. The database state and explicit affirmative decide
whether a write is permitted. Neither an LLM response nor the failure reason
alone can confirm a return.

Use LOCAL-003 to demonstrate takeover. Send a desk message, then resume the
bot. Earlier proposals cannot be confirmed after release. For LOCAL-004,
show the switch to prepaid after explicit consent. A pending link does not prove payment.
On a remaining open case, STOP must suppress operator contact and reminders.
The no-reply timer test avoids waiting two hours.

## 15–18 min · Engineering tradeoffs

- FastAPI, server HTML and PostgreSQL keep one service. Background tasks use
  leases and row locks. Polling covers dropped webhooks, at the cost of a
  shared 30-call/minute/key budget and a slow cold scan.
- Show [feed.py](../rescue/feed.py) and [tms.py](../rescue/tms.py).
  Every page and checkpoint commit together. Retry reads briefly with jitter.
  Never infer that a timed-out write failed.
- Show the [v1.1 sandbox adapter](../rescue/sandbox.py). The direct AWB query
  avoids a 40-page cold scan. Check the UUID in the re-attempt event, the date
  and slot, and the shipment status. An encrypted key survives the second turn.
  State the 300/300 known-sample result separately from actual sandbox tests.

## 18–20 min · Week one and scope

Compare matched mature dispatch cohorts. Measure confirmed returns / pilot COD
AWBs dispatched, successful first post-NDR deliveries / AWBs actually re-attempted,
median resolution, reply rate and age of unresolved cases. Ask ops to validate the
31% baseline denominator and provide delivery scans. Targets at four weeks are
RTO below 24%, actual re-attempt success above 70% and median resolution below
two hours.

Defer real WhatsApp, voice, custom payments, per-brand configuration and
speculative savings. Finish by naming the next proof required, a confirmed change through the deployed
URL read back on the owner's sandbox tenant.
