# Architecture

NDR Rescue is one Python web service and one PostgreSQL database. When a cash-on-delivery parcel fails (an NDR, or non-delivery report), the customer chats with a bot that can book a re-attempt, correct the address, send a prepaid link or confirm a return. Each change is written to the Dellivery TMS sandbox and read back before the bot tells the customer it worked. A desk agent sees the same cases and can take over any chat.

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

A single process serves the web pages and the JSON API and runs a background thread. There's no queue, cache or second service. Everything shared, including the rate-limit budget and the timers, lives in PostgreSQL, so a restart loses nothing.

## How one customer message flows

1. Find the case. The browser's `/chat/<token>` and the evaluator's `/api/eval/conversations/<id>/messages` both call `Rescue.turn()` in [service.py](rescue/service.py). It locks the case row with `SELECT ... FOR UPDATE`, so two messages for the same case can't run at once.
2. Read the words. [understand.py](rescue/understand.py) checks, in this order: STOP (one acknowledgement, then silence for this shipment for good), abuse, an exact YES, then what the customer wants, the date and slot, address parts and the PIN. If `GEMINI_API_KEY` is set, [model.py](rescue/model.py) can add a hint about the language, topic, day or slot. It only sends Gemini words from a list of delivery terms, so names, phone numbers and addresses never leave the server. A slow or invalid answer is ignored.
3. Decide. [dialogue.py](rescue/dialogue.py) moves the case through `collect → confirm → verifying → booked / resolved`, or to `review`, `handoff` or `closed`. The bot always says the full date back ("2026-12-26 evening IST") and waits for YES before writing anything.
4. Write. On YES the case moves to `verifying` with a new `action_id` (a UUID). A read first checks that the shipment hasn't changed. The write then goes to the TMS with `Idempotency-Key: <action_id>`, so a retry can't book twice.
5. Verify. The app reads the shipment back. The bot only says "booked" when the TMS shows the matching event, for example `REATTEMPT_SCHEDULED` with the same date and slot. If the answer is lost or unclear, the bot asks the customer to wait, the case goes to `review` for the desk, and the background thread reads it again later. The bot never calls a booking a delivery.
6. Reply. The wording comes from [copy.py](rescue/copy.py) in English, Hindi, Hinglish or Tamil. Every message, TMS result and desk action is added to `timeline`.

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

`tenant` is an HMAC of the API key, not the key itself, so the database can't leak keys, and one tenant's cases are never shown to another. The desk only sees the tenant that `TMS_API_KEY` belongs to.

Two partial indexes keep the background jobs cheap: `pending_checks` covers cases in `verifying` and `due_reminders` covers cases with a `remind_at`.

## Background thread

Every 5 seconds, while the process is awake, the thread:

- reads back one `verifying` case that has waited too long (`FOR UPDATE SKIP LOCKED`, with a 2-minute lease)
- sends one reminder that is due, or hands a silent case to the desk an hour after its reminder
- polls the owner's NDR feed if `POLL_ENABLED=true`, which it is on the live site
- deletes expired evaluator keys, every 10 minutes

## Trade-offs

| Choice | Why | Cost |
| --- | --- | --- |
| Rules decide, the model only hints | Hidden test conversations must never trigger a write the customer did not confirm. Rules are testable and free. | Unusual phrasing can end in a clarifying question. Gemini helps read phrasing but has no say in consent. |
| Brand policy in a JSON file, checked at startup | A bad rule breaks the deploy, where I see it, rather than a customer's chat. An action a brand forbids goes to the desk and is never written to the TMS. | Changing a brand means a deploy. Editing brands from the desk would need its own login and an audit trail. |
| Exact-match YES | "yes but not tomorrow" must not book. | Long confirmations ask once more. |
| Idempotency key + read-back before claiming success | The TMS can time out after a write has already gone through. Reading it back is the only proof. | One extra read per write, out of a budget of 30 a minute. |
| PostgreSQL for budget, timers and locks | One less service to run on a free plan, and a restart loses nothing. | Every turn hits the database, which would be slower than Redis at scale. |
| One process with a thread | Free Render gives one instance. | Reminders only run while the instance is awake (see below). |
| Server-rendered HTML, minimal JS | Works on cheap phones, no build step, strict CSP. | The desk refreshes every 4 seconds instead of pushing. |
| STOP scoped to the shipment (AWB) | All sandbox NDRs share one phone number, so a per-phone opt-out silenced unrelated cases. | In production, opt-out should also cover the real phone. |
| Unverified write answers 200 with a hold message | The customer gets an honest status; the desk gets a `review` case. | A client has to read the message to know the write wasn't confirmed; the status code alone won't tell it. |
| Render free + Neon free | No card needed, and Neon's free database doesn't expire (Render's free Postgres expires after 30 days). | Render sleeps after 15 idle minutes, so the first request can take up to a minute. Neon is capped at 0.25 CU so its 100 free CU-hours last the month. |

## Known limits

- Anyone can use the try page at `/` to open a made-up case on the owner's test tenant, through the documented `POST /v1/sandbox/ndr`. The only cap is that tenant's 30 requests a minute. A real deployment wouldn't have this page.
- After 15 idle minutes Render stops the instance. The next request wakes it, which takes up to a minute, and Neon wakes within seconds. Reminders that came due while it slept go out when it wakes.
- The chat is a web page, not a real messaging channel. SMS or WhatsApp would be one more sender that passes messages to `Rescue.turn()`.
- The TMS confirms bookings, not deliveries. The metrics divide verified bookings by contacted shipments and never assume a parcel was delivered.
- The bot doesn't handle payments. It asks the TMS to send a prepaid link and the payment stays pending. It never takes card or UPI details.
- The app doesn't use the TMS webhooks. Polling and direct lookups were enough for one free instance.
- There's no voice call. A free Twilio trial only rings one verified number, so nobody else could try it.
