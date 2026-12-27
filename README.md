# Dellivery NDR Rescue

Recover failed cash-on-delivery shipments through a web chat and an operations desk.

**Live: <https://dellivery-ndr-rescue-h8g1.onrender.com>**, connected to the real
Dellivery v1.1 TMS sandbox. All four write-backs and STOP were checked on the
deployed URL on 25 December 2026 ([results](#live-checks-on-25-december-2026)).
The free instance sleeps when idle, so the first request can take about a minute.

[Architecture](ARCHITECTURE.md) · [Discovery and measurement](docs/discovery.md) · [20-minute walkthrough](docs/walkthrough.md) · [Offline evidence](docs/evaluation.md) · [Sandbox evidence](docs/sandbox.md) · [Render and Neon setup](docs/render.md) · [Gemini test](#test-gemini-from-your-laptop)

[Mobile chat screenshot](docs/screens/customer.png) · [Ops console screenshot](docs/screens/desk.png)

## Live demo and test logins

**Quickest test:** open the [live link](https://dellivery-ndr-rescue-h8g1.onrender.com),
choose a language and what went wrong. A fresh shipment is created in the real
sandbox and its chat opens. Tap a suggested reply (a slot, **Yes**, return or pay
online) or type your own. Then open the desk to see the same case and its TMS result.

| What | Where | Login |
| --- | --- | --- |
| Customer chat | [Home page](https://dellivery-ndr-rescue-h8g1.onrender.com): pick a case type | none |
| Ops desk | [/ops](https://dellivery-ndr-rescue-h8g1.onrender.com/ops) | user `desk`, password `7t0pPna7ix86hqwoLbrn3kH4` |
| Evaluator API | `POST /api/eval/conversations` | your own sandbox `tms_api_key` in the body |

The desk login is a test credential for a dedicated sandbox tenant with synthetic
customers only. It sees only that tenant's cases, never an evaluator's.

Suggested replies are ordinary text the same rules parse, so tapping and typing
behave identically. To test the evaluator API instead, create a shipment in your
own sandbox tenant:

```sh
base=https://dellivery-ndr-rescue-h8g1.onrender.com/api/eval/conversations
key=YOUR_SANDBOX_KEY   # from POST /v1/sandbox/tenants
awb=$(curl -sS https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/ndr \
  -H "Authorization: Bearer $key" -H 'Content-Type: application/json' \
  -d '{"reason_code":"CUSTOMER_NOT_REACHABLE","language":"en","customer_name":"Test"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["awb"])')
curl -sS "$base" -H 'Content-Type: application/json' -d "{\"awb\":\"$awb\",\"tms_api_key\":\"$key\"}"
# then POST {"text": "tomorrow evening"} and {"text": "yes"} to $base/<conversation_id>/messages
```

## Run the local demo

Tested on Linux x86-64 with Python 3.12 as a non-root user. Commands start in the
repository root. The dev-only pgserver wheel runs disposable PostgreSQL on a
local Unix socket. It needs no database credentials.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
mkdir -p .local
chmod 700 .local
export XDG_RUNTIME_DIR="$PWD/.local" TMPDIR="$PWD/.local"
python -m rescue.dev
```

Choose a temporary password at the prompt. The demo enables local chat, desk and
evaluator, opens five synthetic cases and disables external model calls. It binds
to loopback. Ctrl+C stops it and removes the disposable database.

1. Open [customer chat](http://127.0.0.1:3000/) and choose **Customer unreachable**.
   Send `tomorrow morning`, or `day after tomorrow morning` if tomorrow is Sunday.
   Check that the bot repeats an absolute date and asks before booking.
2. In [ops](http://127.0.0.1:3000/ops) sign in as `desk` with the temporary
   password. Select LOCAL-001, take over and send a desk reply. The customer's
   next message appears without a bot response.
3. Resume the bot. Send a fresh slot and then `yes`. The console updates every
   four seconds. Expect one verified booking among five contacted AWBs, or 20%.
4. For LOCAL-002 try `Flat 7, Lake Road, near Clock Tower, pincode 12345`, then
   `560001` and `yes`. The mock rejects malformed codes and deliberately
   rejects 999999 to demonstrate an unserved six-digit code. Sandbox mode calls the official
   serviceability endpoint. Do not enter real addresses.
5. Try a return, a prepaid switch or STOP on other cases. STOP gets one
   acknowledgement, then silence that is permanent for that shipment. Restart the demo for fresh cases.

### Exact evaluator hooks

Both are gated by `EVAL_ENABLED=true`. They accept JSON without cookies, browser
headers or ops authentication. Use the independent synthetic tenant below to
avoid cases modified in the demo. The customer page and evaluator call the same
[orchestrator](rescue/service.py).

```sh
base=http://127.0.0.1:3000/api/eval/conversations
curl -sS "$base" -H 'Content-Type: application/json' \
  -d '{"awb":"LOCAL-001","tms_api_key":"local-beta"}'
# Copy the returned conversation_id into cid. Choose a non-Sunday slot.
cid=REPLACE_ME
curl -sS "$base/$cid/messages" -H 'Content-Type: application/json' \
  -d '{"text":"tomorrow afternoon"}'
curl -sS "$base/$cid/messages" -H 'Content-Type: application/json' \
  -d '{"text":"yes"}'
```

The first POST returns `{"conversation_id":"…","messages":[{"text":"…"}]}`.
The second route returns only `{"messages":[{"text":"…"}]}`. Silent turns
return an empty array. Duplicate open cases reuse the ID without a new greeting.
An unverified write returns HTTP 200 with a hold message, no success claim, and
a review case for the desk. A temporarily blocked
lookup returns 503. The 503 is local policy. Unknown cases
return 404 and malformed input returns a sanitized 422.

### Connect your own sandbox tenant

Use a dedicated empty PostgreSQL database, Python 3.12 and
`python -m pip install -r requirements.txt`. Supply DATABASE_URL and secrets via
the process environment or a secret manager. No secret belongs in Git, URLs
or shared command output. Use a separate database from the demo.

Get a test key from the [official sandbox](https://d2fx6o52qv8n2b.cloudfront.net/).
The sandbox supports `POST /v1/sandbox/tenants` with a JSON name. Use only your
own tenant for manual testing. Keep the vault key stable across restarts and
all workers. To generate it once into a private local file, run

```sh
mkdir -p .local
chmod 700 .local
(umask 077; set -C; python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > .local/vault.key)
export TMS_VAULT_KEY="$(cat .local/vault.key)"
```

After securely setting DATABASE_URL, TMS_API_KEY, OPS_USER and OPS_PASSWORD,
run from the repo root. Enable POLL_ENABLED only to ingest the owner's open
events. The evaluator uses direct lookup independently.

```sh
python -m rescue.migrate
TMS_MODE=sandbox EVAL_ENABLED=true DEMO_ENABLED=false POLL_ENABLED=true \
  uvicorn rescue.api:create_app --factory --host 127.0.0.1 --port 3000 --no-access-log
```

Open `/ops`, select a case, then **Open chat** for its private customer link.
If the desk is not needed, omit the owner credentials and disable polling.
The evaluator must still supply its own key in the start body. On a hosted
service, use the platform's port and HTTPS, disable access/body logging and
keep private chat URLs out of analytics.

The migration command runs [numbered SQL files](migrations/) in order and tracks
applied names. For earlier manually migrated development databases, use a new
empty database or apply only the remaining SQL files manually. Never reset a
shared database. The deployed server uses process environment variables. Only the optional local Gemini commands read a .env file.

| Environment variable | Purpose |
| --- | --- |
| DATABASE_URL | PostgreSQL DSN, required outside the disposable demo |
| TMS_MODE | `sandbox` for the official host or `local-fake` for isolated simulation. |
| EVAL_ENABLED | Enables both evaluator POSTs, off by default |
| DEMO_ENABLED | Exposes local synthetic scenario picker and additional fictional shipments. Keep off for any public deployment. |
| TMS_VAULT_KEY | Required in sandbox mode. A stable Fernet key for server-side credential protection. |
| TMS_API_KEY | Owner test tenant for the desk and optional poller. Never a fallback for another evaluator key. |
| POLL_ENABLED | When true, poll the owner sandbox every five seconds. Off by default. |
| OPS_USER, OPS_PASSWORD | Separate HTTP Basic login for the configured tenant. Keep strong credentials private. |
| OPS_TENANT | Local fake only, alpha or beta. In sandbox mode the owner key determines scope. |
| POLL_LOCAL_TENANT | Optional alpha or beta. Poll a page every five seconds when the app is active. Without this flag, evaluator lookup polls on demand. |
| GEMINI_API_KEY, GEMINI_MODEL | Optional Gemini API key and model ID. The default is gemini-3.1-flash-lite. Gemini takes precedence when its key is present. |
| TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, VOICE_TEST_TO, PUBLIC_URL | Optional phone call (bonus). All five set: the desk gets a **Call customer** button. Unset: no call routes exist. |
| NDR_MODEL, OPENAI_API_KEY | Optional model with Chat Completions JSON Schema support. Both are required for outbound calls. Leave unset for deterministic local mode. |

### Test Gemini from your laptop

Follow the local setup above. Use a free-tier AI Studio project with billing
disabled and a key restricted to the Gemini API. Check [Google pricing and data
use](https://ai.google.dev/gemini-api/docs/pricing) first. Free-tier inputs may be
used to improve products. Use fictional details only.

1. Copy `.env.example` to `.env` if it does not exist. Open `.env` in an editor,
   paste the key after `GEMINI_API_KEY=` and save. Leave the example empty.
   Never put the key in chat, a browser form in this app or a commit.
2. Run `python -m tools.gemini_smoke` from the repository root. This sends
   up to four synthetic phrases to Google and checks the returned language,
   topic, date offset and slot. An unavailable or invalid hint fails the check.
   The command never calls the TMS.
3. Run `python -m rescue.dev --gemini` for interactive testing with the fake TMS.
   The ordinary demo, pytest suite and pilot replay disable external inference.
   On Render, set the key using the service's Environment tab. The server never
   loads your laptop's .env.

The optional [model adapter](rescue/model.py) sends only allowlisted delivery words.
It can suggest language, topic, slot and an approved tone. The server parses
address fields locally and controls confirmation, validation and side effects.
Gemini uses Google's [OpenAI-compatible API](https://ai.google.dev/gemini-api/docs/openai). Automated checks use simulated responses. The chat falls back to local rules on timeout, quota errors or invalid output, so a working chat alone cannot verify model access. Unknown words can be lost during
filtering. No external model call is needed for tests.

### Verify

```sh
python -m pip check
python -m pytest -q
# Unzip the official pilot pack outside the repository first.
export PILOT_DIR=/absolute/path/to/unpacked-pilot
PILOT_EVENTS_PATH="$PILOT_DIR/ndr_events.jsonl" python -m pytest -q tests/pilot_feed.py
python -m tools.evaluate "$PILOT_DIR/sample_conversations.jsonl" > .local/results.json
```

For optional end-to-end UI checks, use a fresh running local demo. In another
terminal with Playwright and Chromium installed, run `python -m tools.browser_smoke`.
It prompts for the local desk password, changes only synthetic cases and saves
screenshots under .local. If Chromium is missing, install it with
`python -m playwright install chromium` after installing the Playwright Python package.

## Live checks on 25 December 2026

Run against the deployed URL and the real sandbox with a dedicated test tenant,
reading each shipment back from the TMS afterwards. Hidden evaluator conversations
were not available and are not claimed.

| Case | Bot behaviour | TMS shipment afterwards |
| --- | --- | --- |
| Re-attempt, English, "please come early tomorrow" | Proposed 2026-12-26 morning, nothing written before YES, a second YES got no reply | `REATTEMPT_SCHEDULED` once, next attempt 2026-12-26 morning |
| Address, Hindi, PIN 999999 then 400013 | Rejected the unserviceable PIN, confirmed the full address | `ADDRESS_UPDATED` |
| Cash not ready, Tamil, pay online | Asked to confirm, then said the payment is still pending | `PAYMENT_LINK_SENT`, payment mode `PREPAID_PENDING` |
| Refused, Hinglish, send it back | Asked to confirm, then confirmed the return | `RTO_CONFIRMED` |
| STOP, then "yes" | No reply to either | `CUSTOMER_OPTED_OUT`, `opted_out: true` |
| New case after that STOP | Normal greeting (opt-out is per shipment) | unchanged |

Also checked: `/healthz` 200, `/ops` 401 without login and 200 with it, the demo
route 404, `no-store`, CSP and `no-referrer` headers, and Gemini hints answering on
Render. Turns took 0.2–1.4 s on a warm instance. Cold start was not measured.

### Second live run · 26 December 2026 (commit 44c64c9, polling on)

| Case | Result | TMS afterwards |
| --- | --- | --- |
| Home page, Hindi, tapped `2026-12-28 सुबह` then `हाँ` | Booked; the date shows in the chat history | `REATTEMPT_SCHEDULED`, 2026-12-28 morning |
| `STOP` in a Tamil chat, then `yes`, then `STOP` | One Tamil acknowledgement, then nothing | `opted_out: true` |
| `STOP🛑`, `Please do not send any more messages` | One acknowledgement each | `opted_out: true` |
| `Stop the return, deliver tomorrow`, `No return please` | Asked what the customer wants; no opt-out, no return | unchanged |
| `Day after tomorrow at 5pm`, then `yes` | Proposed and booked the evening slot | `REATTEMPT_SCHEDULED`, 2026-12-28 evening |

With `POLL_ENABLED=true` the desk ingested the owner tenant's open NDRs page by
page (about 2,000 contacted within a few minutes).

### Third live run · 27 December 2026 (commit a7b089f)

| Case | Result |
| --- | --- |
| Refused, Wakefit, "return it" (English and Hinglish) | Greeting "Hi from Wakefit!"; return handed to the desk; TMS unchanged |
| Desk takeover | Desk took over and replied; the customer's next message got no bot reply; after release the bot proposed a slot |
| Desk message with "refund" | Rejected with 422 |

`POST /v1/sandbox/ndr` ignores a requested brand and returned Wakefit for every
new test shipment, so other brands' tone and language rules are verified in
[tests/test_brands.py](tests/test_brands.py), not live.

## Phone call (bonus)

On the desk, **Call customer** phones a case that is waiting for a reply or was handed over for no reply ([rescue/voice.py](rescue/voice.py)). The call reads the question in the case language and offers the same choices as the chat buttons as a keypad menu: "Press 1 for Tue 29 Dec morning", then "Press 1 for Yes". A key press is sent to the agent as the matching chat text, so the explicit YES, brand rules, preflight and TMS read-back all apply. 0 is STOP.

Limits, stated plainly:
- It runs on a Twilio free trial, which only rings one verified phone (`VOICE_TEST_TO`). Sandbox shipments have no real phone numbers. A judge cannot receive the call; production would dial the customer's number from the TMS.
- Only the desk can place a call (login required). Twilio's webhook is checked with its `X-Twilio-Signature`.
- Twilio plays its own trial notice before our message.
- Address fixes are not offered by phone; they need typed text.

## Feature status

| Feature | Status |
| --- | --- |
| Evaluator start and message routes | Live, checked on the deployed URL |
| Re-attempt, address with serviceability check, prepaid link, return | Live, each read back from the TMS |
| STOP: one acknowledgement in the customer's language, then silence, per shipment | Live |
| English, Hindi, Hinglish, Tamil | Live; Gemini hints optional, rules decide |
| One-page try-it flow with tap-to-send replies in four languages | Live |
| Desk: login, tenant-scoped queue, filters, metrics, case history | Live |
| Desk takeover, desk reply, resume bot | Live (27 Dec run) |
| Desk manual read-back of a review case | Built and tested ([tests/test_web.py](tests/test_web.py)) |
| One reminder after an hour of silence, then desk handoff | Built and tested; on Render it runs only while the instance is awake |
| Lost-response reconciliation, rate budget, Retry-After | Built and tested with fault injection ([tests/test_sandbox.py](tests/test_sandbox.py), [tests/test_reliability.py](tests/test_reliability.py)) |
| NDR feed polling (pagination, checkpoint) | Live on Render (`POLL_ENABLED=true`) for the desk tenant |
| G1 Eval harness: 300/300 outcomes and ₹ cost per rescued shipment | Built ([results](docs/evaluation.md#cost-per-rescued-shipment)) |
| G2 Per-brand tone, allowed actions and languages ([brands.json](rescue/brands.json)) | Live for Wakefit; other brands tested offline ([tests/test_brands.py](tests/test_brands.py)) |
| Bonus: phone call to a customer who has not replied (Twilio, keypad) | Built and tested offline ([tests/test_voice.py](tests/test_voice.py)); live call not yet checked |
| SMS or WhatsApp, delivery confirmation, payment collection, webhooks | Not built ([why](ARCHITECTURE.md#known-limits)) |

## AI usage log

Commits by `Yug Dhawan` and `coolboy-dev` are the same person, the author.

| When | Tool | Used for | How it was checked |
| --- | --- | --- | --- |
| 20–22 Dec | OpenAI Codex (cloud) | First implementation from the author's brief: slice, sandbox adapter, conversation rules, desk, tests, offline replay and docs (the first 14 commits) | 131 tests, 300/300 pilot replay, pilot feed test, sandbox contract notes in [docs/sandbox.md](docs/sandbox.md) |
| 24–25 Dec | Claude Code (Claude Opus 5.5) | Audit and setup on the author's laptop; hidden-conversation probes; live sandbox probes; the fixes in the 25 Dec commits; GitHub, Render and Neon setup; this README section, [ARCHITECTURE.md](ARCHITECTURE.md) | Each fix has a regression test shown to fail without it; 172 tests and 300/300 replay after every change; live runs above |
| Runtime | Gemini 3.1 Flash Lite | Optional hints for language, topic, day and slot | Four-language smoke test; rules still decide consent and writes |

What the checks changed:

- A probe found that everyday confirmations ("ok", "theek hai", "ஆமாம்") dropped a
  pending proposal and that polite opt-outs got answers. Fixed with 19 cases.
- Live sandbox testing, not the test suite, showed that every sandbox NDR shares one
  phone number, so a per-phone STOP silenced all later cases. STOP is now per shipment.
- The original 409 for an unverified write was replaced by 200 with an honest hold
  message, and a busy pre-write check now keeps the proposal instead of handing off.
- The first Render deploy failed its health check on Neon's pooled endpoint. The
  cause was reproduced locally before the fix.

The author chose the scope, supplied all keys privately, chose the hosting, and
approved every push and deploy. Keys live only in git-ignored local files and
Render's secret settings. Claude Code ran scripts that read them on the laptop
but never printed them, and the Git history was scanned clean of secrets.

## Mandatory features and evidence

| Rubric | Code | Checks |
| --- | --- | --- |
| M1 Discovery | [Two-page note](docs/discovery.md) | Baselines, denominators, scope and unknowns |
| M2 Integration | [Adapter](rescue/sandbox.py), [limiter](rescue/tms.py), [feed](rescue/feed.py) | [HTTP contract](tests/test_sandbox.py) and [reliability](tests/test_reliability.py) |
| M3 Agent | [Dialogue](rescue/dialogue.py), [language](rescue/understand.py), [contact](rescue/contact.py) | [Four languages, changes of mind, PIN and reminder](tests/test_conversation.py) |
| M4 Write-back | [Orchestration](rescue/service.py), [timeline](rescue/ops.py) | [Exact routes and lost response](tests/test_slice.py) |
| M5 Ops | [Web routes](rescue/web.py), [views](rescue/templates/) | [Filters, metrics, takeover and isolation](tests/test_web.py) |
| M6 Safety | [Filtered model input](rescue/model.py), [opt-out](rescue/contact.py) | No free-form payment flow, no commercial promises, STOP acknowledged once then silent |

Each key has a distinct rate budget of 30 calls per rolling minute, shared
through PostgreSQL. Reads have at most three attempts with jitter, a two-second
retry window and a three-second transport timeout per attempt. Retry-After can
pause the whole tenant past a turn's deadline. A blocked lookup returns 503.
An unverified action goes to review. See [reconciliation](docs/sandbox.md).

A successful evaluator lookup stores only encrypted credentials with a 24-hour
lifetime renewed by a new valid lookup. Expired entries are rejected immediately
and removed by maintenance. Owner credentials come from environment configuration.
Use the same vault key for the lifetime of the database. Changing it changes
tenant identifiers and requires a migration plan.

Local policy allows one reminder per case, an hour after the bot's last unanswered
question, then desk handoff after another silent hour. Each question restarts the
timer. A reminder drops any pending proposal, so a later YES cannot confirm it.
STOP, closure, takeover or a write in progress cancels the timer.
The desk counts unique contacted shipments. Verified actions include return,
address correction, booking and prepaid link initiation. Booked rescue percentage
counts only bookings divided by contacted AWBs. No delivery scans are inferred.
