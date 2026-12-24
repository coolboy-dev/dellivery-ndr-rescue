# Dellivery NDR Rescue

Recover failed cash-on-delivery shipments through a web chat and an operations desk.

**The v1.1 sandbox adapter is connected and tested locally.** The disposable
demo uses a fake. No public deployment has been made. See the
[contract and sandbox evidence](docs/sandbox.md) for verified results and gaps.

[Discovery and measurement](docs/discovery.md) · [20-minute walkthrough](docs/walkthrough.md) · [Offline evidence](docs/evaluation.md) · [Render setup](docs/render.md) · [Gemini test](#test-gemini-from-your-laptop)

[Mobile chat screenshot](docs/screens/customer.png) · [Ops console screenshot](docs/screens/desk.png)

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
5. Try a return, a prepaid switch or STOP on other cases. STOP is silent
   and permanent for that shipment. Restart the demo for fresh cases.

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

## Mandatory features and evidence

| Rubric | Code | Checks |
| --- | --- | --- |
| M1 Discovery | [Two-page note](docs/discovery.md) | Baselines, denominators, scope and unknowns |
| M2 Integration | [Adapter](rescue/sandbox.py), [limiter](rescue/tms.py), [feed](rescue/feed.py) | [HTTP contract](tests/test_sandbox.py) and [reliability](tests/test_reliability.py) |
| M3 Agent | [Dialogue](rescue/dialogue.py), [language](rescue/understand.py), [contact](rescue/contact.py) | [Four languages, changes of mind, PIN and reminder](tests/test_conversation.py) |
| M4 Write-back | [Orchestration](rescue/service.py), [timeline](rescue/ops.py) | [Exact routes and lost response](tests/test_slice.py) |
| M5 Ops | [Web routes](rescue/web.py), [views](rescue/templates/) | [Filters, metrics, takeover and isolation](tests/test_web.py) |
| M6 Safety | [Filtered model input](rescue/model.py), [opt-out](rescue/contact.py) | No free-form payment flow, no commercial promises, silent STOP |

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

## Live smoke checklist · outstanding until deployment

- [ ] After owner approval, create the public GitHub repo after brief unlock,
      publish only tracked source and configure a single HTTPS service and database.
- [ ] Run migrations, set the sandbox and evaluator flags, disable the demo,
      configure secrets and check that the authenticated desk is tenant-scoped.
- [ ] Use a fresh sandbox AWB from the owner's test key. Start without login or
      extra headers, change a slot, inspect TMS before confirmation, confirm once
      and verify exactly one matching event and the correct next attempt.
- [ ] Compare the deployed browser and evaluator histories. Exercise PIN
      correction, four languages, takeover, one reminder, opt-out, RTO and
      prepaid pending status. Simulate network failures only in local tests.
- [ ] Check the public link and all M1–M6 evidence before the owner submits by
      **27 December 2026, 11:59 p.m. IST**. A local pass earns no live proof.
