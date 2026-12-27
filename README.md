# Dellivery NDR Rescue

When a cash-on-delivery parcel can't be delivered, this app chats with the customer, works out what they want and fixes the shipment in the TMS. An ops desk watches every case and can take over.

Live: <https://dellivery-ndr-rescue-h8g1.onrender.com>. It talks to the real Dellivery v1.1 TMS sandbox. On 25 December 2026 I ran all four kinds of write and a STOP on the deployed URL and read each shipment back ([results](#live-checks-on-25-december-2026)). It's on Render's free plan, which sleeps when nobody uses it, so the first request can take up to a minute.

[Architecture](ARCHITECTURE.md) · [Discovery and measurement](docs/discovery.md) · [20-minute walkthrough](docs/walkthrough.md) · [Offline evidence](docs/evaluation.md) · [Sandbox evidence](docs/sandbox.md) · [Render and Neon setup](docs/render.md) · [Gemini test](#test-gemini-from-your-laptop)

[Mobile chat screenshot](docs/screens/customer.png) · [Ops console screenshot](docs/screens/desk.png)

## Live demo and test logins

The quickest test: open the [live link](https://dellivery-ndr-rescue-h8g1.onrender.com), pick a language and what went wrong with the delivery. The app creates a fresh shipment in the real sandbox and opens its chat. Tap one of the suggested replies (a slot, Yes, return, pay online) or type your own. Then open the desk to see the same case and what the TMS recorded.

| What | Where | Login |
| --- | --- | --- |
| Customer chat | [Home page](https://dellivery-ndr-rescue-h8g1.onrender.com): pick a case type | none |
| Ops desk | [/ops](https://dellivery-ndr-rescue-h8g1.onrender.com/ops) | user `desk`, password `7t0pPna7ix86hqwoLbrn3kH4` |
| Evaluator API | `POST /api/eval/conversations` | your own sandbox `tms_api_key` in the body |

The desk login is a test account. It belongs to a sandbox tenant I created for this project, with made-up customers, and it can only see that tenant's cases. It never sees an evaluator's.

A suggested reply sends ordinary text, and the same rules read it, so tapping and typing behave the same way. To test the evaluator API, create a shipment in your own sandbox tenant:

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

I tested this on Linux x86-64 with Python 3.12, as a normal user (not root). Run the commands from the repository root. The dev-only pgserver package starts a throwaway PostgreSQL on a local socket, so you don't need database credentials.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
mkdir -p .local
chmod 700 .local
export XDG_RUNTIME_DIR="$PWD/.local" TMPDIR="$PWD/.local"
python -m rescue.dev
```

It asks you to choose a temporary password. The demo turns on the chat, the desk and the evaluator routes, opens five made-up cases and makes no calls to outside models. It only listens on 127.0.0.1. Ctrl+C stops it and deletes the database.

1. Open the [customer chat](http://127.0.0.1:3000/) and choose Customer unreachable. Send `tomorrow morning`, or `day after tomorrow morning` if tomorrow is a Sunday. The bot should repeat the exact date and ask before it books anything.
2. Open [ops](http://127.0.0.1:3000/ops) and sign in as `desk` with your temporary password. Select LOCAL-001, take over and send a reply as the desk. The customer's next message shows up with no bot answer.
3. Hand the case back to the bot. Send a new slot, then `yes`. The desk refreshes every four seconds. You should see one verified booking out of five contacted AWBs, which is 20%.
4. For LOCAL-002, send `Flat 7, Lake Road, near Clock Tower, pincode 12345`, then `560001` and `yes`. The local mock rejects badly formed pincodes, and it also rejects 999999 on purpose to show what happens with a six-digit pincode that isn't served. In sandbox mode the app asks the official serviceability endpoint instead. Don't type real addresses.
5. On the other cases, try a return, a switch to prepaid or STOP. STOP gets one acknowledgement and then the bot stays silent for that shipment for good. Restart the demo to get fresh cases.

### Exact evaluator hooks

Both routes only exist when `EVAL_ENABLED=true`. They take plain JSON, with no cookies, browser headers or desk login. Use the separate made-up tenant below so you don't hit cases you already changed in the demo. The customer page and the evaluator routes go through the same [code](rescue/service.py).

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

The first POST returns `{"conversation_id":"…","messages":[{"text":"…"}]}` and the second returns `{"messages":[{"text":"…"}]}`. When the bot has nothing to say, `messages` is an empty list. Starting a case that is already open gives back the same ID with no second greeting.

If a write can't be verified, the reply is still HTTP 200, but the message only asks the customer to wait, and the case goes to the desk for review. The app returns 503 when it has paused lookups to stay inside the TMS rate limit. That 503 is this app's own policy. Unknown cases get 404, and bad input gets a 422 that doesn't echo the input back.

### Connect your own sandbox tenant

You need an empty PostgreSQL database of your own (not the demo one), Python 3.12 and `python -m pip install -r requirements.txt`. Pass DATABASE_URL and the keys through environment variables or a secret manager. Keys never go in Git, in URLs or in output you share.

Get a test key from the [official sandbox](https://d2fx6o52qv8n2b.cloudfront.net/), which offers `POST /v1/sandbox/tenants` with a JSON name. Only test with your own tenant. The vault key must stay the same across restarts and across workers. To generate it once into a private local file:

```sh
mkdir -p .local
chmod 700 .local
(umask 077; set -C; python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > .local/vault.key)
export TMS_VAULT_KEY="$(cat .local/vault.key)"
```

Set DATABASE_URL, TMS_API_KEY, OPS_USER and OPS_PASSWORD, then run the commands below from the repo root. Turn on POLL_ENABLED only if you want the desk to pull in your own tenant's open NDRs. The evaluator routes look up their shipment directly either way.

```sh
python -m rescue.migrate
TMS_MODE=sandbox EVAL_ENABLED=true DEMO_ENABLED=false POLL_ENABLED=true \
  uvicorn rescue.api:create_app --factory --host 127.0.0.1 --port 3000 --no-access-log
```

Open `/ops`, select a case and click Open chat to get that customer's private chat link. If you don't need the desk, leave out the owner key and the desk login and keep polling off. The evaluator still has to send its own key when it starts a conversation. On a hosted service, use the platform's port and HTTPS, turn off access and body logging, and keep private chat links out of analytics.

`python -m rescue.migrate` runs the [numbered SQL files](migrations/) in order and remembers which ones it has applied. If you migrated a development database by hand earlier, start with a new empty database or apply the missing files yourself. Never reset a shared database. The server reads its settings from environment variables; only the optional local Gemini commands read a .env file.

| Environment variable | Purpose |
| --- | --- |
| DATABASE_URL | PostgreSQL connection string. Needed everywhere except the throwaway demo. |
| TMS_MODE | `sandbox` for the official TMS, or `local-fake` for the offline mock. |
| EVAL_ENABLED | Turns on both evaluator POST routes. Off by default. |
| DEMO_ENABLED | Shows the local scenario picker and extra made-up shipments. Keep it off on anything public. |
| TMS_VAULT_KEY | Needed in sandbox mode. A Fernet key that encrypts stored TMS keys. Keep it the same forever. |
| TMS_API_KEY | The owner's test tenant, used by the desk and the poller. The app never uses it in place of an evaluator's key. |
| POLL_ENABLED | When true, checks the owner's sandbox for new NDRs every five seconds. Off by default. |
| OPS_USER, OPS_PASSWORD | Login for the desk. Use a strong password and keep it private. |
| OPS_TENANT | Local mock only: alpha or beta. In sandbox mode the owner key decides the tenant. |
| POLL_LOCAL_TENANT | Optional, alpha or beta. Polls the local mock every five seconds while the app runs. Without it, the evaluator lookup fetches cases when asked. |
| GEMINI_API_KEY, GEMINI_MODEL | Optional Gemini key and model ID. The default model is gemini-3.1-flash-lite. If the key is set, Gemini is used. |
| NDR_MODEL, OPENAI_API_KEY | Optional other model that supports Chat Completions with a JSON schema. Set both to use it. Leave both unset to run on rules alone. |

### Test Gemini from your laptop

Do the local setup above first. Use a free-tier AI Studio project with billing turned off and a key that only works for the Gemini API. Read [Google's pricing and data use](https://ai.google.dev/gemini-api/docs/pricing) before you start: Google may use free-tier inputs to improve its products, so only send made-up details.

1. Copy `.env.example` to `.env` if you don't have one. Open `.env` in an editor, paste your key after `GEMINI_API_KEY=` and save. Leave `.env.example` empty. Never put the key in a chat, in a form in this app or in a commit.
2. Run `python -m tools.gemini_smoke` from the repository root. It sends up to four made-up phrases to Google and checks the language, topic, day and slot that come back. It fails if Gemini doesn't answer or answers with something invalid. It never calls the TMS.
3. Run `python -m rescue.dev --gemini` to try it in the chat against the fake TMS. The normal demo, the tests and the pilot replay never call an outside model. On Render, put the key in the service's Environment tab; the server doesn't read your laptop's .env.

The [model adapter](rescue/model.py) only sends Gemini words from an allowlist of delivery terms. Gemini can suggest the language, the topic, a slot and a tone from an approved list. Everything else stays on the server: it reads addresses itself, and only its own rules decide what to confirm, what to check and what to write. Gemini is called through Google's [OpenAI-compatible API](https://ai.google.dev/gemini-api/docs/openai), and the automated tests use fake responses. If Gemini times out, runs out of quota or returns something invalid, the chat carries on with local rules. That means a chat that works doesn't prove Gemini is working. The allowlist can also drop words Gemini would have understood. None of the tests need a model.

### Verify

```sh
python -m pip check
python -m pytest -q
# Unzip the official pilot pack outside the repository first.
export PILOT_DIR=/absolute/path/to/unpacked-pilot
PILOT_EVENTS_PATH="$PILOT_DIR/ndr_events.jsonl" python -m pytest -q tests/pilot_feed.py
python -m tools.evaluate "$PILOT_DIR/sample_conversations.jsonl" > .local/results.json
```

For an optional browser check, start a fresh local demo. Then, in another terminal with Playwright and Chromium installed, run `python -m tools.browser_smoke`. It asks for the local desk password, only touches made-up cases and saves screenshots in .local. If Chromium is missing, install the Playwright Python package and then run `python -m playwright install chromium`.

## Live checks on 25 December 2026

These ran against the deployed URL and the real sandbox, on a test tenant I created for it. After each case I read the shipment back from the TMS. I don't have the hidden evaluator conversations, so I make no claim about them.

| Case | What the bot did | TMS shipment afterwards |
| --- | --- | --- |
| Re-attempt, English, "please come early tomorrow" | Offered 2026-12-26 morning, wrote nothing before YES, didn't answer a second YES | `REATTEMPT_SCHEDULED` once, next attempt 2026-12-26 morning |
| Address, Hindi, PIN 999999 then 400013 | Turned down the unserved PIN, then confirmed the full address | `ADDRESS_UPDATED` |
| Cash not ready, Tamil, pay online | Asked to confirm, then said the payment is still pending | `PAYMENT_LINK_SENT`, payment mode `PREPAID_PENDING` |
| Refused, Hinglish, send it back | Asked to confirm, then confirmed the return | `RTO_CONFIRMED` |
| STOP, then "yes" | No reply to either (this was before STOP got an acknowledgement) | `CUSTOMER_OPTED_OUT`, `opted_out: true` |
| New case after that STOP | Normal greeting, because opt-out is per shipment | unchanged |

I also checked that `/healthz` returns 200, `/ops` returns 401 without the login and 200 with it, the demo route returns 404, the `no-store`, CSP and `no-referrer` headers are set, and Gemini hints work on Render. On a warm instance each turn took 0.2 to 1.4 seconds. I didn't time a cold start that day.

### Second live run · 26 December 2026 (commit 44c64c9, polling on)

| Case | Result | TMS afterwards |
| --- | --- | --- |
| Home page, Hindi, tapped `2026-12-28 सुबह` then `हाँ` | Booked, and the date shows in the chat history | `REATTEMPT_SCHEDULED`, 2026-12-28 morning |
| `STOP` in a Tamil chat, then `yes`, then `STOP` | One acknowledgement in Tamil, then nothing | `opted_out: true` |
| `STOP🛑`, `Please do not send any more messages` | One acknowledgement each | `opted_out: true` |
| `Stop the return, deliver tomorrow`, `No return please` | Asked what the customer wants. No opt-out, no return | unchanged |
| `Day after tomorrow at 5pm`, then `yes` | Offered and booked the evening slot | `REATTEMPT_SCHEDULED`, 2026-12-28 evening |

With `POLL_ENABLED=true` the desk pulled in the owner tenant's open NDRs one page at a time and had contacted about 2,000 within a few minutes.

### Third live run · 27 December 2026 (commit a7b089f)

| Case | Result |
| --- | --- |
| Refused, Wakefit, "return it" (English and Hinglish) | Greeted with "Hi from Wakefit!". The return went to the desk and the TMS was left unchanged |
| Desk takeover | The desk took over and replied. The bot didn't answer the customer's next message. After the desk handed back, the bot offered a slot |
| Desk message containing "refund" | Rejected with 422 |

`POST /v1/sandbox/ndr` ignores the brand you ask for and gave Wakefit for every new test shipment. So the tone and language rules for other brands are only checked in [tests/test_brands.py](tests/test_brands.py), not live.

## Feature status

| Feature | Status |
| --- | --- |
| Evaluator start and message routes | Live, checked on the deployed URL |
| Re-attempt, address with serviceability check, prepaid link, return | Live, each read back from the TMS |
| STOP: one acknowledgement in the customer's language, then silence for that shipment | Live |
| English, Hindi, Hinglish, Tamil | Live. Gemini hints are optional and the rules decide |
| One-page try-it flow with tap-to-send replies in four languages | Live |
| Desk: login, queue for one tenant, filters, metrics, case history | Live |
| Desk takeover, desk reply, hand back to the bot | Live (27 Dec run) |
| Desk asks the TMS again about a case under review | Built and tested ([tests/test_web.py](tests/test_web.py)) |
| One reminder after an hour of silence, then hand to the desk | Built and tested. On Render it only runs while the instance is awake |
| Recovering from a lost TMS response, rate budget, Retry-After | Built and tested with injected faults ([tests/test_sandbox.py](tests/test_sandbox.py), [tests/test_reliability.py](tests/test_reliability.py)) |
| Polling the NDR feed (paging, checkpoint) | Live on Render (`POLL_ENABLED=true`) for the desk tenant |
| G1 Replay of 300 conversations (300/300) and ₹ cost per rescued shipment | Built ([results](docs/evaluation.md#cost-per-rescued-shipment)) |
| G2 Tone, allowed actions and languages per brand ([brands.json](rescue/brands.json)) | Live for Wakefit. Other brands tested offline ([tests/test_brands.py](tests/test_brands.py)) |
| Voice call for customers who don't reply | Not built. A free Twilio trial can only ring my own phone, so judges couldn't try it |
| SMS or WhatsApp, delivery confirmation, payment collection, webhooks | Not built ([why](ARCHITECTURE.md#known-limits)) |

## AI usage log

`Yug Dhawan` and `coolboy-dev` in the commit history are both me.

| When | Tool | What I used it for | How I checked it |
| --- | --- | --- | --- |
| 20 to 22 Dec | OpenAI Codex (cloud) | The first version, built from my brief: the first slice, sandbox adapter, conversation rules, desk, tests, offline replay and docs (the first 14 commits) | 131 tests, 300/300 on the pilot replay, the pilot feed test, and the sandbox notes in [docs/sandbox.md](docs/sandbox.md) |
| 24 to 27 Dec | Claude Code (Claude Opus 5.5) | Auditing and setting it up on my laptop, probing it with tricky conversations and against the live sandbox, the fixes since 25 Dec, the try-it page and reply buttons, the STOP acknowledgement, G1 and G2, GitHub, Render and Neon setup, this section and [ARCHITECTURE.md](ARCHITECTURE.md) | Every fix has a test that fails without it. All tests (196 now) and the 300/300 replay passed after each change, plus the live runs above |
| Runtime | Gemini 3.1 Flash Lite | Optional hints for language, topic, day and slot | A smoke test in all four languages. The rules still decide consent and writes |

What the checks caught:

- A probe showed that everyday confirmations ("ok", "theek hai", "ஆமாம்") threw away a pending proposal, and that the bot answered polite opt-outs. I fixed both and added 19 test cases.
- Testing against the live sandbox (the test suite missed it) showed that every sandbox NDR has the same phone number. A STOP per phone number would have silenced every later case, so STOP now applies per shipment.
- An unverified write used to return 409. It now returns 200 with an honest "please wait" message. A busy check before writing now keeps the proposal instead of handing the case to the desk.
- The first Render deploy failed its health check on Neon's pooled endpoint. I reproduced the failure locally before fixing it.

I chose the scope and the hosting, entered every key myself, and approved every push and deploy. The keys are only in git-ignored local files and in Render's secret settings. Claude Code ran scripts on my laptop that used them, but it never printed them, and I scanned the Git history for secrets and found none.

## Mandatory features and evidence

| Rubric | Code | Checks |
| --- | --- | --- |
| M1 Discovery | [Two-page note](docs/discovery.md) | Baselines, denominators, scope and unknowns |
| M2 Integration | [Adapter](rescue/sandbox.py), [limiter](rescue/tms.py), [feed](rescue/feed.py) | [HTTP contract](tests/test_sandbox.py) and [reliability](tests/test_reliability.py) |
| M3 Agent | [Dialogue](rescue/dialogue.py), [language](rescue/understand.py), [contact](rescue/contact.py) | [Four languages, changes of mind, PIN and reminder](tests/test_conversation.py) |
| M4 Write-back | [Orchestration](rescue/service.py), [timeline](rescue/ops.py) | [Exact routes and lost response](tests/test_slice.py) |
| M5 Ops | [Web routes](rescue/web.py), [views](rescue/templates/) | [Filters, metrics, takeover and isolation](tests/test_web.py) |
| M6 Safety | [Filtered model input](rescue/model.py), [opt-out](rescue/contact.py) | No free-text payment flow, no commercial promises, STOP acknowledged once and then silence |

Each TMS key gets its own budget of 30 calls per rolling minute, counted in PostgreSQL so every worker shares it. A read is tried at most three times, with random jitter, inside a two-second retry window, and each try times out after three seconds. A Retry-After from the TMS can pause the whole tenant for longer than one turn is allowed to take; then the lookup returns 503. An action that can't be verified goes to review. The details are in [docs/sandbox.md](docs/sandbox.md).

When an evaluator's lookup succeeds, the app stores its key encrypted, for 24 hours. Each new valid lookup renews that. Expired keys are refused straight away and cleaned up later. The owner's key comes from the environment. Use one vault key for the whole life of the database: changing it changes the tenant IDs and would need a migration plan.

The bot sends at most one reminder per case, an hour after its last unanswered question, and hands the case to the desk after another silent hour. Each new question restarts the timer. A reminder cancels any pending proposal, so a later YES can't confirm it. STOP, closing the case, a desk takeover or a write in progress cancels the timer.

The desk counts each contacted shipment once. Verified actions are a return, an address correction, a booking and starting a prepaid link. The booked rescue percentage is bookings divided by contacted AWBs. The app has no delivery scans, so it never assumes a parcel was delivered.
