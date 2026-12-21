# Dellivery NDR Rescue

Recover failed cash-on-delivery shipments through a web chat and an operations desk.

**Local simulation only.** The app uses a synthetic TMS and PostgreSQL. The
[official sandbox documentation](https://d1koyi9gmfyw6w.cloudfront.net/) could
not be reached from this workspace. No sandbox adapter, live tenant or live
deployment has been verified. Never put a real TMS key into this version.

[Discovery and measurement](docs/discovery.md) · [20-minute walkthrough](docs/walkthrough.md) · [Offline evidence](docs/evaluation.md)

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
   rejects 999999 to demonstrate an unserved six-digit code. Actual serviceability
   is unknown. Do not enter real addresses.
5. Try a return, an online payment request or STOP on other cases. STOP is silent
   and persists across the contact's cases. Restart the demo for fresh cases.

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
return an empty array. Duplicate starts reuse the ID without a new greeting.
An unverified write returns HTTP 409 and no success claim. A temporarily blocked
lookup returns 503. Those two status choices are local policy. Unknown cases
return 404 and malformed input returns a sanitized 422.

### Persistent local setup

With an empty dedicated PostgreSQL database, install `requirements.txt`, set
`DATABASE_URL` securely in the shell and run the following. Use one worker because
the fake's upstream state lives in memory. Cases and timers survive a restart.
If fake upstream evidence disappears, reconciliation holds for review.

```sh
python -m rescue.migrate
TMS_MODE=local-fake EVAL_ENABLED=true DEMO_ENABLED=true \
  uvicorn rescue.api:create_app --factory --host 127.0.0.1 --port 3000 --no-access-log
```

The migration command runs [numbered SQL files](migrations/) in order and tracks
applied names. For earlier manually migrated development databases, use a new
empty database or apply only the remaining SQL files manually. Never reset a
shared database. The app does not load dotenv files.

| Environment variable | Purpose |
| --- | --- |
| DATABASE_URL | PostgreSQL DSN, required outside the disposable demo |
| TMS_MODE | Only `local-fake` is implemented. Other values fail startup when routes are active. |
| EVAL_ENABLED | Enables both evaluator POSTs, off by default |
| DEMO_ENABLED | Exposes local synthetic scenario picker and additional fictional shipments. Keep off for any public deployment. |
| OPS_USER, OPS_PASSWORD, OPS_TENANT | Set all three for the desk. HTTP Basic is separate from eval. Use a strong password and HTTPS outside loopback. Synthetic tenants are alpha and beta. |
| POLL_LOCAL_TENANT | Optional alpha or beta. Poll a page every five seconds when the app is active. Without this flag, evaluator lookup polls on demand. |
| NDR_MODEL, OPENAI_API_KEY | Optional model with Chat Completions JSON Schema support. Both are required for outbound calls. Leave unset for deterministic local mode. |

The optional [model adapter](rescue/model.py) sends only allowlisted delivery words.
It can suggest language, topic, slot and an approved tone. The server parses
address fields locally and controls confirmation, validation and side effects.
The model call was tested with a stub only. Unknown words can be lost during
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

## Integration boundary

The [official pack](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1)
names `POST /v1/sandbox/tenants` for key creation. Kickoff describes 50 events
per page, 30 calls/minute/key, unreliable webhooks, transient 500s,
`Idempotency-Key` deduplication, pincode checks, opt-out and TMS-issued payment
links. These are the available facts. Synthetic offsets, read-back fields,
PIN rules and action names in [the fake](rescue/fake.py) are local assumptions.

- [Feed](rescue/feed.py) commits the page and its checkpoint atomically. Unique
  tenant/NDR IDs prevent duplicate ingestion. The demo seed assumes one NDR
  per AWB. Confirm selection semantics for repeated attempts before connecting.
- [Gateway](rescue/tms.py) counts every attempt against one PostgreSQL rolling
  budget per synthetic tenant, one key each. Reads have up to three tries,
  jitter, a two-second retry window and a three-second per-attempt timeout.
  Retry-After blocks all calls for the tenant. A cold 40-page scan can exceed
  the limit and return 503. Direct AWB lookup support is an important unknown.
- A confirmed intent commits first. Its UUID is the idempotency key. The service
  sends at most one write and checks the result against the original action.
  Unknown results go to the desk. A two-minute lease enables read-only recovery
  of interrupted work. The operator's recheck also only reads.
- The local app resolves synthetic keys immediately to tenant aliases. No real
  credential vault is wired up. Keep browser capability URLs and conversation
  IDs private. Disable HTTP access logs and body capture. Limit retention of
  operator history and pending address data before handling real customers.
- One reminder after one hour, then handoff after another hour, are local
  defaults. A reply, STOP, closure or takeover cancels it. Prepaid creates a
  desk request only. There is no payment collection or payment link.

## Live smoke checklist · outstanding

- [ ] Confirm the current official host, authentication, AWB lookup, pagination,
      endpoint payloads, success evidence, opt-out scope, idempotency lifetime
      and read-after-write guarantees. Use only the owner's sandbox tenant.
- [ ] Implement the documented adapter and encrypted server-side credential
      retention for evaluator turns. Scope every access to its tenant and clear
      secrets on expiry. Keep the fake and public demo picker disabled.
- [ ] After explicit owner approval, use a public repository created after
      unlock and an HTTPS deployment with persistent PostgreSQL. Check the
      required flag, migrations, worker, HTTPS desk auth and redaction.
- [ ] From a signed-out client, start one real test AWB, propose and change a slot.
      Inspect TMS before confirmation. Confirm once and independently read the
      saved action, date and slot. Match both JSON envelopes and desk history.
- [ ] Verify the four languages, bad PIN then correction, refusal, prepaid limits,
      silent STOP, single reminder and human takeover. Check tenant isolation.
      Exercise timeout, 429, 500 and lost-response faults only against the fake.
- [ ] Verify the live link and mandatory features before the owner submits by
      **27 December 2026, 11:59 p.m. IST**. A local pass earns no live proof.
