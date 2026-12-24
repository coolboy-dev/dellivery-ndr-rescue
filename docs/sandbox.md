# TMS v1.1 · contract and evidence

On 21 December 2026 the app used the [official sandbox](https://d2fx6o52qv8n2b.cloudfront.net/)
from a local process. The dedicated test tenant was created via
`POST /v1/sandbox/tenants` with a name. Its returned key, shipment identifiers
and raw customer data are excluded from this repo. The service returned 2,000
seeded events. The v1.1 README says each tenant has its own ID prefixes and
fresh attempt times. Do not send sample-file AWBs to the sandbox.

## Documented contract

The root page documents Bearer authorization, 30 requests/minute/key, 429 with
Retry-After, transient 5xx failures and the Idempotency-Key header on writes.
Kickoff explicitly describes server deduplication when that header is present.

| Request | Use |
| --- | --- |
| `GET /v1/ndr?awb=…` | Direct evaluator lookup with the supplied key. Require one open row matching the requested AWB. |
| `GET /v1/ndr?status=open&page=1&per_page=50` | Poll for outreach. Process data and persist next_page in the same transaction. A null cursor ends the scan. The following cycle restarts at page 1. |
| `GET /v1/shipments/{awb}` | Read current status, address, next attempt, payment state, opt-out and timeline. |
| `GET /v1/pincodes/{pincode}` | Require a six-digit PIN without a leading zero and both valid and serviceable true. An unreachable check holds the case. |

Use POST on the following suffixes of `/v1/shipments/{awb}`. Fields on the
right describe evidence actually observed through shipment reads. They are
stricter implementation checks than the short root documentation supplies.

| Suffix | Submitted fields | Evidence required by the adapter |
| --- | --- | --- |
| `reattempt` | date in YYYY-MM-DD, slot, note containing the action UUID | REATTEMPT_SCHEDULED status, exact next_attempt date and slot, one REATTEMPT_SCHEDULED event with that UUID in its detail |
| `address` | line1, landmark, original shipment city, pincode | All four address fields match plus one ADDRESS_UPDATED event |
| `payment-mode` | mode set to prepaid | PREPAID_PENDING and one PAYMENT_LINK_SENT event. No payment credentials, collection, or claim of settlement. |
| `rto` | reason describing the confirmed return | RTO_CONFIRMED status and one RTO_CONFIRMED event |
| `opt-out` | empty object | opted_out true. The sandbox also recorded CUSTOMER_OPTED_OUT. |

The allowed re-attempt window is today through three days ahead in India,
excluding Sundays. Valid slots are morning, afternoon and evening. Address
changes stay within the original city. The bot repeats the city before
confirmation. Cross-city rerouting is outside the pilot.

## Why the lost-response path is safe

1. Lock the case and check explicit confirmation. Require an unchanged COD NDR
   with only failed-delivery history, no scheduled attempt and no opt-out. If
   we cannot establish that starting state, send nothing and queue for the desk.
2. Commit the proposed fields, UUID and verifying phase in PostgreSQL. Then
   send the write with that UUID as Idempotency-Key.
3. Read the same AWB with the same credential after either a response or a
   timeout. A match completes the turn. On a transient failure only, an
   explicitly unchanged shipment permits one immediate retry with the same
   key and payload, unless STOP or takeover intervened. Check again afterward.
4. A mismatch, unreadable state or duplicate event means manual review.
   A crash leaves a two-minute lease. The worker and operator rechecks only
   read. They never replay a stale action. A read after a key expires fails closed.

STOP is a separate path. Suppression commits locally first, scoped to the tenant
and AWB, which is also the scope of the upstream opt-out endpoint. On 25 December
every NDR created through `POST /v1/sandbox/ndr` had the same phone number, so the
earlier per-phone scope made one STOP return 404 for every later fresh case on that
key. Per-customer suppression needs an agreed customer identifier first. The desk can recheck failures without sending another
message. A confirmed return or opt-out is distinct from a delivery.

Remaining unknowns include upstream deduplication lifetime, consistency delay,
cross-shipment opt-out scope and behaviour when multiple open NDRs share an AWB.
A changing paginated feed is rescanned, with tenant/NDR uniqueness guarding
duplicates. Neither a successful POST nor a locally stored UUID alone is proof.

## What was exercised

- Read two consecutive 50-row pages and a single-AWB result. Observed distinct
  valid-but-unserved and serviceable pincodes.
- In an initial contract pass, held the four resolution writes pending schema
  confirmation. Read-only rechecks later matched all four. STOP was silent.
- On five fresh cases the two evaluator routes drove a re-attempt, corrected
  address following an invalid PIN, prepaid link, RTO and STOP. An independent
  shipment read found one corresponding event per case. The app was recreated
  between proposal and confirmation with the same database and vault key.
- On another Tamil case, proposed morning through eval and changed to evening
  in the private browser route. A pre-confirmation read showed no booking. After
  confirmation the sandbox showed one evening booking and ops showed the case.
  Checked the unauthenticated 401 and authenticated desk view.
- Lost-response injection, throttling, malformed read-back and conflicting IDs
  belong in [local HTTP tests](../tests/test_sandbox.py). No deliberate failure
  was injected into the public sandbox. No public deployment has been tested.
