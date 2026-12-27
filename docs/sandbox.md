# TMS v1.1 · contract and evidence

On 21 December 2026 I ran the app locally against the [official sandbox](https://d2fx6o52qv8n2b.cloudfront.net/). I created a test tenant just for this with `POST /v1/sandbox/tenants` and a name. Its key, its shipment IDs and its raw customer data are not in this repo. The tenant came with 2,000 seeded events. The v1.1 README says each tenant gets its own ID prefixes and fresh attempt times, so don't send AWBs from the sample files to the sandbox.

## Documented contract

The sandbox's root page documents Bearer auth, a limit of 30 requests a minute per key, 429 responses with Retry-After, occasional 5xx failures and the Idempotency-Key header on writes. The kickoff call says the server deduplicates writes that carry that header.

| Request | Use |
| --- | --- |
| `GET /v1/ndr?awb=…` | Direct evaluator lookup with the supplied key. Require one open row matching the requested AWB. |
| `GET /v1/ndr?status=open&page=1&per_page=50` | Poll for outreach. Process data and persist next_page in the same transaction. A null cursor ends the scan. The following cycle restarts at page 1. |
| `GET /v1/shipments/{awb}` | Read current status, address, next attempt, payment state, opt-out and timeline. |
| `GET /v1/pincodes/{pincode}` | Require a six-digit PIN without a leading zero and both valid and serviceable true. An unreachable check holds the case. |

Writes are POSTs to these paths under `/v1/shipments/{awb}`. The right-hand column is what I actually saw when reading shipments back. The adapter checks for all of it, which is stricter than the short docs on the root page.

| Suffix | Submitted fields | Evidence required by the adapter |
| --- | --- | --- |
| `reattempt` | date in YYYY-MM-DD, slot, note containing the action UUID | REATTEMPT_SCHEDULED status, exact next_attempt date and slot, one REATTEMPT_SCHEDULED event with that UUID in its detail |
| `address` | line1, landmark, original shipment city, pincode | All four address fields match plus one ADDRESS_UPDATED event |
| `payment-mode` | mode set to prepaid | PREPAID_PENDING and one PAYMENT_LINK_SENT event. No payment credentials, collection, or claim of settlement. |
| `rto` | reason describing the confirmed return | RTO_CONFIRMED status and one RTO_CONFIRMED event |
| `opt-out` | empty object | opted_out true. The sandbox also recorded CUSTOMER_OPTED_OUT. |

A re-attempt can be booked from today up to three days ahead (India time), but not on a Sunday. The slots are morning, afternoon and evening. An address change has to stay in the original city, and the bot says the city back before asking to confirm. Moving a parcel to another city is outside the pilot.

## Why the lost-response path is safe

1. Lock the case and check that the customer confirmed it. The shipment must still be an unchanged COD NDR, with nothing but failed deliveries in its history, no attempt scheduled and no opt-out. If the app can't confirm that, it sends nothing and queues the case for the desk.
2. Save the proposed fields, the UUID and the `verifying` phase in PostgreSQL, then send the write with that UUID as its Idempotency-Key.
3. Read the same AWB with the same key, whether the write answered or timed out. If it matches, the turn is done. Only after a temporary failure, and only if the read shows the shipment is still unchanged, the app retries once straight away with the same key and payload, unless the customer sent STOP or the desk took over in the meantime. Then it reads again.
4. A mismatch, an unreadable shipment or a duplicate event goes to manual review. If the app crashes, the case keeps a two-minute lease. The background worker and the desk's recheck only read; they never resend an old action. If the key has expired, the read fails and nothing is assumed.

STOP works differently. The opt-out is saved locally first, for that tenant and AWB, which is also what the TMS opt-out endpoint covers. On 25 December every NDR created with `POST /v1/sandbox/ndr` had the same phone number, so the earlier per-phone opt-out made one STOP block every later case on that key with a 404. Opting a whole customer out would need an agreed customer ID first. The desk can recheck a failed opt-out without sending the customer another message. A confirmed return or opt-out is not a delivery.

Still unknown: how long the TMS remembers an idempotency key, how long a write takes to show up in reads, whether an opt-out covers other shipments, and what happens when several open NDRs share an AWB. The feed changes while you page through it, so the app scans it again and relies on the tenant plus NDR uniqueness rule to skip duplicates. A successful POST is not proof of a change, and neither is a UUID saved locally.

## What was exercised

- Read two 50-row pages in a row and a single-AWB lookup. Saw pincodes that were valid but not served, and pincodes that were served.
- In the first pass over the contract, the four kinds of write went to the desk until I'd confirmed their format. Reading the shipments again later showed all four matched. STOP got no reply at that point (the one-line acknowledgement came on 26 December).
- On five fresh cases, the two evaluator routes drove a re-attempt, an address fix after an invalid PIN, a prepaid link, a return and a STOP. A separate read of each shipment found exactly one matching event per case. Between the proposal and the YES, I restarted the app with the same database and vault key.
- On another case, in Tamil, I proposed morning through the evaluator route and changed it to evening in the browser chat. A read before the YES showed no booking. After the YES, the sandbox showed one evening booking and the desk showed the case. I also checked the desk returns 401 without the login and works with it.
- Lost responses, throttling, bad read-backs and conflicting IDs are tested in [local HTTP tests](../tests/test_sandbox.py). I didn't inject failures into the public sandbox. The deployed site was checked later; see the [README live checks](../README.md#live-checks-on-25-december-2026).
