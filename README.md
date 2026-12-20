# Dellivery NDR Rescue

**Milestone 2 · local simulation only.** English, one unreachable COD case,
one confirmed re-attempt. The TMS is an in-memory fake. Never enter real
keys or customer data. No live lookup, payment action, or write is wired up.

## Reproduce

From this directory on Linux with Python 3.12, as a non-root user, run

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
mkdir -p .local && chmod 700 .local
XDG_RUNTIME_DIR="$PWD/.local" TMPDIR="$PWD/.local" python -m pytest -q
```

Tests use pgserver to run disposable PostgreSQL over a Unix socket, apply
[both migrations](migrations/) and exercise FastAPI in process.
They never use your DATABASE_URL. The [contract test](tests/test_slice.py)
shows both JSON responses and checks the timeline from another connection.

For a separate offline test, download and unzip the pilot pack outside this
repo and point `PILOT_EVENTS_PATH` at its `ndr_events.jsonl`. The test takes
about 61 seconds. It consumes only NDR ID, AWB and reason.

```sh
PILOT_EVENTS_PATH=/path/to/ndr_events.jsonl python -m pytest -q tests/pilot_feed.py
```

For an optional local session, set DATABASE_URL in your shell to an empty
development PostgreSQL database. Apply both migrations once and run one worker.
For an existing milestone 1 database apply **only** 002_reliability.sql.

```sh
python - <<'PY'
import os
from pathlib import Path
import psycopg
with psycopg.connect(os.environ["DATABASE_URL"]) as db:
    for migration in sorted(Path("migrations").glob("*.sql")):
        db.execute(migration.read_text())
PY
EVAL_ENABLED=true TMS_MODE=local-fake uvicorn rescue.api:create_app --factory --host 127.0.0.1 --port 3000 --no-access-log
```

Use the local FastAPI docs at `http://127.0.0.1:3000/docs`. With the evaluator
flag off, neither POST route is registered.

1. POST `/api/eval/conversations` with `{"awb":"LOCAL-001","tms_api_key":"local-alpha"}`.
2. POST `/api/eval/conversations/{id}/messages` using the returned ID and
   `{"text":"YYYY-MM-DD afternoon"}`. Substitute a date from today to three
   days ahead in India, excluding Sundays. The bot repeats the date and slot.
3. Send `{"text":"yes"}` to the same route. Check for a verified booking and
   inspect `SELECT * FROM timeline ORDER BY seq` in your local database.

Use `local-beta` for a separate tenant. Reopening the same case returns its
existing ID without sending a second opening. PostgreSQL persists the case,
but restarting the app clears the fake's bookings. Use a fresh database for
a clean replay. Treat conversation IDs as private because the second route
has no login. The fake maps synthetic keys to tenant names immediately.
A real server-side credential store remains to be designed.

## How to review reliability

1. [Feed](rescue/feed.py) checks the local key's tenant via the service,
   then finds an event in that tenant's indexed feed or polls on demand.
   A page and its next token commit together. Duplicate NDR IDs are ignored
   within a tenant. The fake uses 50 rows per page and synthetic offsets.
   Optionally set `POLL_LOCAL_TENANT=alpha` or `beta` to fetch a page every
   five seconds while the evaluator is enabled. Polling indexes events only.
2. [Call policy](rescue/tms.py) locks one PostgreSQL budget row per synthetic
   tenant (one key each). All attempts count toward 30 in a rolling minute.
   Reads get at most three tries with jitter, a three-second transport timeout
   per attempt and a two-second retry window. The fake simulates timeouts.
   Retry-After in seconds or HTTP-date form pauses that tenant across workers.
   A blocked lookup returns 503. Later calls resume from the saved page.
   A cold 2,000-event scan needs 40 calls. Confirm direct lookup support
   before relying on cold scans for the evaluator.
3. [Confirmation](rescue/service.py) locks the conversation, commits the slot
   and action UUID, then sends one write with that UUID as Idempotency-Key.
   A lost response still requires a matching read. Failure to verify, including
   throttling, leaves a review case. Check `SELECT id, action_id FROM
   conversations WHERE phase='review'` in the development database.
4. [Job loop](rescue/api.py) checks for work every five seconds in the service.
   A two-minute lease lets an interrupted intent become eligible for read-back.
   Recovery never sends a write or chat. The internal operator recheck also
   reads only, logs the operator event and has no public route. The operator
   UI and auth are future work. Restarting the whole fake loses its upstream
   state, so missing evidence goes to review even if a local intent exists.

The [failure tests](tests/test_reliability.py) exercise page resumption,
a shared limit across service instances, parallel confirmations, throttling,
lost acknowledgements and process interruption before and after a write.

## Review checklist

These are working labels based on the requested features. Live proof is outstanding.

| ID | Module | Proof to capture |
| --- | --- | --- |
| M1 | TMS ingestion | Correct tenant and AWB, no gaps or duplicates across pages |
| M2 | Chat | Reason-specific openings and four-language turns |
| M3 | Resolution | Corrected details, serviceable pincode and explicit confirmation before mutation |
| M4 | Write-back | Exactly one matching booking after a lost response, uncertain results held for review |
| M5 | Contact controls | One reminder at most, no bot contact after STOP or takeover |
| M6 | Ops | Replay the timeline, take over and distinguish bookings from actual deliveries |

## What the sources establish

The [pilot pack](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1)
README names POST `/v1/sandbox/tenants` for key creation. We have not called it.
Kickoff describes a paginated NDR feed (50 per page), unreliable webhooks,
30 requests/minute/key, occasional 500s and deduplication with
`Idempotency-Key`. It also describes pincode validation, opt-out and
TMS-issued payment links. Client workflows include a re-attempt, corrected
address with landmark, prepaid request and confirmed RTO. Sample labels are
offline examples only. The pack supplies no wire contract for those actions.

The [sandbox docs](https://d1koyi9gmfyw6w.cloudfront.net/) were blocked by
the workspace proxy. Confirm authentication, AWB lookup, page traversal,
payloads and response fields, key scope and retention, and a way to identify
the committed action after a timeout. The fake compares every booking field
including a local UUID. Whether the sandbox exposes equivalent evidence is
unknown. HTTP 409 with a held message is a provisional local choice for an
unverified write. The slice never replays it.

See [discovery](docs/discovery.md) for users, measurement and boundaries.
