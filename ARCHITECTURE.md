# Architecture

NDR Rescue is one Python web service in front of one PostgreSQL database. A customer
whose cash-on-delivery parcel failed (an NDR, non-delivery report) chats with a bot
that can book a re-attempt, correct the address, send a prepaid link or confirm a
return. Every change is written to the Dellivery TMS sandbox and then read back
before the customer is told it worked. A desk agent watches the same cases and can
take over any chat.

Live: <https://dellivery-ndr-rescue-h8g1.onrender.com> (Render free web service,
Neon free Postgres, both in Singapore / ap-southeast-1).

## Diagram

```mermaid
flowchart LR
    C[Customer browser<br>/ try page, /chat/token] -->|tap or type| W
    E[Evaluator<br>JSON API] -->|POST /api/eval/...| A
    D[Desk agent<br>/ops, Basic auth] -->|takeover, reply, read-back| W
    subgraph S[One uvicorn process on Render]
        W[web.py<br>Jinja pages] --> R
        A[api.py<br>JSON routes, /healthz] --> R
        R[service.py<br>Rescue orchestrator]
        R --> U[understand.py<br>rules: language, YES, STOP, dates]
        R --> M[model.py<br>optional Gemini hint]
        R --> G[tms.py Gateway<br>30/min budget, retries]
        J[background thread<br>every 5 s] --> R
    end
    U -.->|allowlisted words only| GM[(Gemini API)]
    M -.-> GM
    G -->|sandbox.py<br>HTTPS + Idempotency-Key| T[(Dellivery TMS sandbox)]
    R <--> P[(PostgreSQL on Neon)]
    G <--> P
```

One process does everything: web pages, JSON API and a background thread. There is
no queue, cache or second service. PostgreSQL holds all shared state, including the
rate-limit budget and timers, so a restart loses nothing.

## How one customer message flows

1. **Find the case.** `/chat/<token>` (browser) or `/api/eval/conversations/<id>/messages`
   (evaluator) both call `Rescue.turn()` in [service.py](rescue/service.py). The row is
   locked with `SELECT ... FOR UPDATE`, so two messages for one case cannot interleave.
2. **Read the words.** [understand.py](rescue/understand.py) checks, in order: STOP
   (one acknowledgement, then silence forever for this shipment), abuse, an exact-match YES, then intent, date
   and slot, address parts and PIN. If `GEMINI_API_KEY` is set, [model.py](rescue/model.py)
   may add a hint (language, topic, day offset, slot). Only allowlisted delivery words
   are sent, never names, phone numbers or addresses. A slow or invalid answer is ignored.
3. **Decide.** [dialogue.py](rescue/dialogue.py) moves the case through
   `collect → confirm → verifying → booked / resolved`, or to `review`, `handoff` or
   `closed`. The bot always repeats an absolute date ("2026-12-26 evening IST") and
   asks for YES before anything is written.
4. **Write.** On YES the case enters `verifying` with a fresh `action_id` (UUID).
   Before writing, a preflight read checks the shipment is still unchanged. The
   write goes to the TMS with `Idempotency-Key: <action_id>`, so a retry can never
   book twice.
5. **Verify.** The shipment is read back. Only if the TMS shows the matching event
   (for example `REATTEMPT_SCHEDULED` with the same date and slot) does the bot say
   it is booked. If the answer is lost or unclear the reply is a hold message,
   the case goes to `review` for the desk, and the background thread re-reads it
   later. A booking is never called a delivery.
6. **Reply.** Copy comes from [copy.py](rescue/copy.py) in English, Hindi, Hinglish
   or Tamil. Every message, TMS result and desk action is appended to `timeline`.

## Main files

| File | Job |
| --- | --- |
| [api.py](rescue/api.py) | App factory, evaluator routes, `/healthz`, background thread |
| [web.py](rescue/web.py) | Customer chat and desk pages, Basic auth, same-origin checks |
| [service.py](rescue/service.py) | `Rescue`: start a case, run a turn, write and verify, recover |
| [dialogue.py](rescue/dialogue.py) | The phase machine: what to ask or propose next |
| [understand.py](rescue/understand.py) | Deterministic language, YES, STOP, abuse, date and address rules |
| [model.py](rescue/model.py) | Optional Gemini or OpenAI-compatible hint with JSON Schema output |
| [brands.py](rescue/brands.py), [brands.json](rescue/brands.json) | Per-brand greeting tone, actions the bot may confirm, reply languages |
| [contact.py](rescue/contact.py) | Timeline, opt-out (suppression) and the one-reminder rule |
| [tms.py](rescue/tms.py) | Gateway: per-tenant budget, retries with jitter, Retry-After |
| [sandbox.py](rescue/sandbox.py) | Real TMS client, encrypted credentials, tenant alias |
| [fake.py](rescue/fake.py) | In-memory TMS for tests and the local demo |
| [feed.py](rescue/feed.py) | Paged NDR feed polling with a saved checkpoint |
| [ops.py](rescue/ops.py) | Desk queries and metrics |
| [migrate.py](rescue/migrate.py) | Runs [migrations/](migrations/) in order, once each |

## Data model

| Table | One row per | Key columns |
| --- | --- | --- |
| `conversations` | NDR case (`UNIQUE (tenant, ndr_id)`) | `phase`, `language`, `reason`, `brand`, `delivery_day`, `slot`, `details` (address draft), `action_id` (unique), `chat_id` (private link token), `stopped`, `owned` (desk took over), `remind_at`, `reminded_at`, `check_after` (next read-back), `opened_at`, `resolved_at` |
| `timeline` | Event in a case | `seq`, `conversation_id`, `actor` (customer, bot, tms, system, operator), `detail`, `public_message` |
| `ndr_events` | NDR seen in the feed or lookup | `tenant`, `ndr_id`, `awb`, `brand`, `reason`, `preferred` language, `contact_ref`, `city`, `attempted_at` |
| `suppressions` | Opted-out contact | `tenant`, `contact_ref` (the AWB in sandbox mode), `action_id`, `verified` (TMS opt-out read back) |
| `tms_budget` | Tenant | `requests` (timestamps in the last minute), `blocked_until` (from Retry-After) |
| `feed_progress` | Tenant | `next_page` checkpoint |
| `sandbox_credentials` | Evaluator tenant | `ciphertext` (Fernet-encrypted key), `expires_at` (24 h) |

`tenant` is never the raw API key. It is an HMAC of the key, so the database cannot
leak keys and two tenants never see each other's cases. The desk only sees the tenant
of `TMS_API_KEY`.

Partial indexes keep the background jobs cheap: `pending_checks` (cases in
`verifying`), `due_reminders` (cases with `remind_at`).

## Background thread

Every 5 seconds, while the process is awake, it:

- re-reads one stale `verifying` case (`FOR UPDATE SKIP LOCKED`, a 2-minute lease);
- sends one due reminder, or hands a silent case to the desk an hour after the reminder;
- polls the owner's NDR feed if `POLL_ENABLED=true` (on in the live deployment);
- deletes expired evaluator credentials every 10 minutes.

## Trade-offs

| Choice | Why | Cost |
| --- | --- | --- |
| Rules decide, the model only hints | Hidden test conversations must never trigger a write the customer did not confirm. Rules are testable and free. | Unusual phrasing can fall through to a clarifying question. Gemini helps with phrasing, never with consent. |
| Brand policy in a JSON file, checked at startup | A bad rule fails the deploy instead of a live chat. Forbidden actions go to the desk, never to the TMS. | Changing a brand needs a deploy; a desk editor would need auth and audit. |
| Exact-match YES | "yes but not tomorrow" must not book. | Long confirmations ask once more. |
| Idempotency key + read-back before claiming success | The TMS can time out after a write succeeded. Read-back is the only proof. | An extra read per write, against a 30/min budget. |
| PostgreSQL for budget, timers and locks | One less service to run on a free plan. A restart loses nothing. | Every turn touches the database; slower than Redis at scale. |
| One process with a thread | Free Render gives one instance. | Reminders only run while the instance is awake (see below). |
| Server-rendered HTML, minimal JS | Works on cheap phones, no build step, strict CSP. | The desk refreshes every 4 seconds instead of pushing. |
| STOP scoped to the shipment (AWB) | All sandbox NDRs share one phone number, so a per-phone opt-out silenced unrelated cases. | In production, opt-out should also cover the real phone. |
| Unverified write answers 200 with a hold message | The customer gets an honest status; the desk gets a `review` case. | Clients must read the text, not the status code. |
| Render free + Neon free | No card, Neon does not expire (Render Postgres expires after 30 days). | Render sleeps after 15 idle minutes, so the first request takes about a minute. Neon is capped at 0.25 CU so 100 CU-hours last the month. |

## Known limits

- **Public try page.** `/` lets anyone open a synthetic case on the owner's test
  tenant through the documented `POST /v1/sandbox/ndr`. It is capped only by that
  tenant's 30 requests a minute; a real deployment would remove it.

- **Cold start.** After 15 idle minutes Render stops the instance. The next request
  wakes it (about a minute) and Neon wakes within seconds. Reminders that fell due
  while asleep are sent on wake.
- **No real channel.** The chat is a web page. SMS or WhatsApp would be another
  sender in front of `Rescue.turn()`.
- **No delivery truth.** The TMS confirms a booking, not a delivery. Metrics count
  verified bookings divided by contacted shipments and never infer a delivery.
- **No payment handling.** The bot only asks the TMS to send a prepaid link; the
  status stays pending. It never accepts card or UPI details.
- **Webhooks not used.** The TMS documents them; polling and direct lookup were
  enough for a single free instance.
