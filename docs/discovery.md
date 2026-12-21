# Dellivery NDR Rescue · pilot discovery

## Who needs what

A customer who missed a cash-on-delivery (COD) parcel needs a way to fix the
problem in their own language or decline without pressure. Today about 18%
of COD shipments fail on the first attempt. The 40-person Gurugram desk works
from a spreadsheet and reaches about 35% by phone, often after the courier
has marked a return. Each return to origin (RTO) costs the brand ₹150–200
in freight. The courier needs one correct instruction for the next run.
The desk needs history and takeover. Ops leadership needs evidence that
more parcels actually arrive.

## Week one

Agree on pilot brands and a follow-up window with ops. Pull the previous
comparable week from the desk and TMS, then compare equally mature cohorts
by brand and failure reason. Count distinct AWBs, deduplicating repeated
events. Show cohort sizes, missing outcomes and still-open cases. Keep
immature cohorts provisional. Reconcile the client's definition of the
31% baseline before comparing it to the proposed measures below.

| Measure | Proposed counting rule | Baseline and target |
| --- | --- | --- |
| Pilot RTO rate | Confirmed returns among pilot COD shipments dispatched that week / all pilot COD shipments dispatched that week. Also report the same ratio restricted to shipments with an NDR. | Reported 31%, denominator unknown. Below 24% by week four. |
| Re-attempt success | AWBs delivered on the first actual post-NDR attempt / AWBs with that attempt made, grouped by first NDR week. Track bookings awaiting an attempt separately. | Unknown. Above 70% by week four. |
| Resolution time | Median from failed attempt to first TMS-verified resolution among resolved cases. Show unresolved share and age alongside. | Unknown. Under two hours by week four. |
| Outreach and reach | Of eligible NDR cases, share with first chat sent within 30 minutes of failure and share with a customer reply, separately. Report opt-outs excluded. | Aim for 100% timely outreach. Phone reach is only a reference. |

For the console, label **booked rescue %** as unique contacted NDR AWBs
with a verified re-attempt booking / unique contacted NDR AWBs. Count
contact at first outbound chat. A booking says nothing about delivery.
Without downstream scans and dispatch totals, report delivery and full
RTO rates as unavailable. The seed events and sample dialogues supply
neither. Wait for actual costs and outcomes before estimating cost per delivery.

## Pilot boundary and risks

Poll for failures. Use web chat in English, Hindi, Hinglish and Tamil.
Confirm a new slot, complete address with landmark and serviceable pincode,
or an intended return. Only the TMS sends the prepaid link after consent.
A link is not payment evidence. Allow one reminder, then hand off. Give the desk immediate control.
Exclude real messaging, calls, custom payments, brand-specific logic and
commercial promises.

Duplicate bookings penalise couriers. Persist the decision before sending,
verify the result and hold ambiguity for ops. Suppress contact on STOP.
Keep phone numbers and addresses out of AI and application logs. Confirm the actual
outcome feed, idempotency duration and scope of opt-outs before the pilot.

Based on [pilot v1.1](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip),
client brief, kickoff transcript and both JSONL schemas.
