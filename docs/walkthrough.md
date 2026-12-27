# A 20-minute walkthrough

Start a fresh `python -m rescue.dev` before the call, with the customer page and the signed-in desk in tabs side by side. Have the [test report](evaluation.md) and the [discovery note](discovery.md) open, and the [sandbox evidence](sandbox.md) close by. Say up front that the local demo runs on a simulated TMS, and only show evidence you can reproduce. Practise the [ops role-play and follow-up questions](rehearsal.md) once with the answers covered, and have the fault drill command ready.

## 0 to 2 min · The client problem

"An NDR means the courier could not deliver. The phone desk reaches about 35%
and is often too late. A return to origin costs the brand ₹150 to ₹200 in freight.
The goal is a useful conversation before return, with one correct instruction
on the next courier run."

The 18% first-attempt failure rate and the 31% RTO rate are divided by different things, and we don't fully know what. Check the client brief before you quote them.

## 2 to 6 min · Demonstrate the safe path

1. Select LOCAL-001. Explain the opening from the unreachable reason.
2. Send `tomorrow morning` on a non-Saturday. On Saturday use `day after tomorrow
   morning`. Check the absolute IST date. Show there is no confirmed TMS write.
3. Try `Sunday evening` and then `yes`. A date the bot can't book clears the earlier choice. Send the original date again, change only the slot to `evening` and confirm with `yes`. On the desk timeline, follow the customer's message, the UUID, the TMS check and the bot's reply.
4. Explain why the desk shows 20% with five contacted cases: one verified booking divided by five contacted shipments. It's an early signal, not a delivery rate, because there's no delivery scan.

Show [api.py](../rescue/api.py) and [web.py](../rescue/web.py), which both call [Rescue.turn](../rescue/service.py). The evaluator routes need no login, the desk has its own, and each browser chat link uses a separate private UUID.

## 6 to 9 min · Why only one booking

Draw the order on paper: lock the case → save the confirmed intent → commit → send → read back → tell the customer. Committing first means a crash can't lose the decision, and a second YES finds the case already in `verifying`. The local UUID records what we meant to do; only the TMS can show what it actually saved.

Show `test_lost_acknowledgement` and `test_recover_after_crash_never_writes`. A lost response can mean the courier already has the job. The current turn retries a write that failed temporarily only when a fresh sandbox read shows the shipment unchanged, and then only once, with the same key and payload. The recovery worker only reads, even after a crash before the send. That can leave a valid request waiting for a person, which I accept because a duplicate courier run is the bigger risk.

## 9 to 12 min · A wrong reschedule and recovery

Before the YES, a new complete proposal replaces the old one, an unclear answer cancels it, and a date that has passed fails the second check.

During the write, if the customer confirmed evening but the TMS shows morning, the case goes to review. In Needs desk, look at the original request, the action ID and the time. Take over so the bot stops messaging, and use Recheck TMS to look for the exact booking again. If the TMS still shows a different booking, the case stays open.

If a wrong booking was already verified, tell ops about the mismatch and don't book a second run. The app can't undo a verified booking. The desk has to use the courier's own correction process, check the real outcome separately and record it. Before a live pilot, agree on that correction process, the audit trail and how to get the customer's consent. Never promise a refund or a cancellation the system can't do.

## 12 to 15 min · Language, privacy and handoff

Use LOCAL-002 with a made-up wrong PIN, then correct it. Point to [understand.py](../rescue/understand.py), [dialogue.py](../rescue/dialogue.py) and [model.py](../rescue/model.py). Without a model, the rules handle a limited set of requests. With the Gemini flag and key, the model sees filtered words, suggests a structured hint and picks from approved wording. Only the saved case state and an explicit YES decide whether anything is written. A model answer can't confirm a return, and neither can the failure reason.

Use LOCAL-003 to show a takeover: send a desk message, then hand back to the bot. A proposal from before the takeover can't be confirmed afterwards. On LOCAL-004, show the switch to prepaid after the customer agrees, and point out that a pending link doesn't prove anyone paid. On a case that's still open, show that STOP stops desk messages and reminders. The no-reply timer test means you don't have to wait two hours.

## 15 to 18 min · Engineering tradeoffs

- FastAPI, server-rendered HTML and PostgreSQL keep it to one service. Background jobs use leases and row locks. Polling catches anything a webhook would have missed, but it shares the 30 calls a minute per key and a first full scan is slow.
- Show [feed.py](../rescue/feed.py) and [tms.py](../rescue/tms.py). Each page and its checkpoint are saved in the same transaction. Reads are retried briefly with jitter. A write that timed out is never assumed to have failed.
- Show the [v1.1 sandbox adapter](../rescue/sandbox.py). Looking up the AWB directly avoids a 40-page scan. It checks the UUID in the re-attempt event, the date and slot, and the shipment status. The evaluator's key is stored encrypted, so it still works on the second turn. Keep the 300/300 replay result separate from the real sandbox tests when you talk about them.

## 18 to 20 min · Week one and scope

Compare dispatch cohorts that match and are old enough. Measure confirmed returns divided by pilot COD AWBs dispatched, successful first deliveries after an NDR divided by AWBs that were actually re-attempted, median time to resolve, reply rate and how old the open cases are. Ask ops to confirm what the 31% baseline was divided by, and to share delivery scans. The four-week targets are RTO below 24%, real re-attempt success above 70% and median resolution under two hours.

Leave real WhatsApp, voice calls, custom payments and guessed savings for later. Per-brand rules exist but use example policies until brands give real ones. End with the proof that matters most: a change confirmed through the deployed URL and read back from the owner's sandbox tenant. The README's live checks show that already done.
