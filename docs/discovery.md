# Dellivery NDR Rescue · pilot discovery

## Who needs what

A customer who missed a cash-on-delivery (COD) parcel needs a way to fix it in their own language, or to say no without being pushed. Today about 18% of COD shipments fail on the first attempt. The 40-person desk in Gurugram works from a spreadsheet and reaches about 35% of those customers by phone, often after the courier has already marked the parcel for return. Each return to origin (RTO) costs the brand ₹150 to ₹200 in freight. The courier needs one correct instruction for the next run, the desk needs the history and a way to take over, and ops leadership needs proof that more parcels actually arrive.

## Week one

First, agree with ops which brands are in the pilot and how long to wait for outcomes. Pull the most similar earlier week from the desk and the TMS, and compare cohorts of the same age, split by brand and failure reason. Count each AWB once, even when it has several events. Show how big each cohort is, which outcomes are missing and which cases are still open, and treat cohorts that are too young as provisional. Before comparing anything with the client's 31% baseline, find out how they counted it.

| Measure | Proposed counting rule | Baseline and target |
| --- | --- | --- |
| Pilot RTO rate | Confirmed returns among pilot COD shipments dispatched that week / all pilot COD shipments dispatched that week. Also report the same ratio restricted to shipments with an NDR. | Reported 31%, denominator unknown. Below 24% by week four. |
| Re-attempt success | AWBs delivered on the first actual post-NDR attempt / AWBs with that attempt made, grouped by first NDR week. Track bookings awaiting an attempt separately. | Unknown. Above 70% by week four. |
| Resolution time | Median from failed attempt to first TMS-verified resolution among resolved cases. Show unresolved share and age alongside. | Unknown. Under two hours by week four. |
| Outreach and reach | Of eligible NDR cases, share with first chat sent within 30 minutes of failure and share with a customer reply, separately. Report opt-outs excluded. | Aim for 100% timely outreach. Phone reach is only a reference. |

On the console, "booked rescue %" is the number of contacted NDR AWBs with a verified re-attempt booking, divided by all contacted NDR AWBs, each counted once. A shipment counts as contacted when the first chat message goes out. A booking doesn't tell you the parcel was delivered. Without delivery scans and dispatch totals, the delivery rate and the full RTO rate are unavailable, and the seed events and sample dialogues contain neither. Cost per delivery has to wait for real costs and outcomes.

## Pilot boundary and risks

The pilot polls the TMS for failures and chats on the web in English, Hindi, Hinglish and Tamil. It can confirm a new slot, a full address with a landmark and a serviceable pincode, or a return. After the customer agrees, the TMS (not the app) sends the prepaid link, and a sent link doesn't mean anyone has paid. The bot sends one reminder, then hands over, and the desk can take control at any time. Real messaging channels, calls, custom payments and commercial promises are out of scope. Per-brand rules were added later as an extra (G2), using example policies.

A duplicate booking costs the courier a wasted run. So the app saves its decision before it sends anything, checks the result, and leaves anything unclear for ops. STOP ends all contact. Phone numbers and addresses stay out of the model and the logs. Before the pilot starts, confirm with Dellivery where real outcomes come from, how long an idempotency key lasts and what an opt-out covers.

Based on [pilot v1.1](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip),
client brief, kickoff transcript and both JSONL schemas.
