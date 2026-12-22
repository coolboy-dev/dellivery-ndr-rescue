# Free Render deployment checklist

The [Blueprint](../render.yaml) defines one Python web service and one PostgreSQL
database in Singapore. Both explicitly use the free plan. The database accepts
internal connections only. The app runs migrations before starting Uvicorn,
disables access logs, and probes the migrated database at `/healthz`. A probe
does not call the TMS or Gemini. Future app deploys are manual.

## Before creating anything

- [ ] Verify the target workspace, resource names and billing page. A workspace
  allows one active free Postgres database. Use a workspace with no payment
  method or confirmed zero overage exposure. A free compute plan alone cannot
  prevent bandwidth or build charges. Stop if the proposed price is nonzero.
- [ ] Use a reviewed source snapshot on a Git provider accessible to Render.
  A local folder or ZIP cannot be the Blueprint source. The competition also
  requires a public GitHub repository created after the brief unlocked.
- [ ] Review the Blueprint plan before applying it. Never adopt an unrelated
  resource with the same name. Avoid automatic Blueprint sync and preview apps.
- [ ] Check [Render's free limits](https://render.com/docs/free). A web service
  sleeps after 15 minutes of inactivity and can take about a minute to wake.
  Polling, recovery and reminders wait while asleep. The database expires
  after 30 days. Check the judging dates and test cold starts before submission.

## Configuration

Use **New → Blueprint** with the reviewed repository and `render.yaml`. Enter
the following only in Render's secret prompts. On later changes use the service's
**Environment** tab and redeploy. Render ignores `sync: false` entries on resync.

| Setting | Value to supply privately |
| --- | --- |
| TMS_VAULT_KEY | One stable Fernet key generated as in the README. Store a private backup. |
| TMS_API_KEY | The owner's dedicated test tenant, used for the desk. |
| OPS_USER and OPS_PASSWORD | Separate desk login with a strong unique password. |
| GEMINI_API_KEY | A restricted Gemini key on a free-tier project with billing disabled. |

Render supplies DATABASE_URL from the internal database connection string.
The default Gemini model is configurable. If intentionally running without
inference, omit the Gemini secret entry from the Blueprint before initial
deployment and disclose that only local rules are active. Never enter a dummy key.

The demo picker is disabled. Evaluator endpoints accept the specified bodies
without desk authentication. Background polling starts disabled to avoid opening
thousands of seed cases and consuming owner quota during setup. A start request
performs a direct AWB lookup. Start a fresh shipment under the **owner** key to
populate the desk. Other tenants remain invisible to that desk. To demonstrate
automatic outreach, explicitly enable POLL_ENABLED on the dedicated test tenant
after checking the volume and remaining quota. Verify the poller while awake.

## After startup

- [ ] Check HTTPS, `/healthz` (200), `/ops` (401 without login), and
  `POST /demo/LOCAL-001` (404). Confirm a signed-in desk works.
- [ ] Run the [live checklist](../README.md#live-smoke-checklist--outstanding-until-deployment).
  Verify the shipment independently in the owner's TMS. Record only redacted evidence.
- [ ] Confirm the deployment is reachable from outside the owner account, including
  after a cold start. Keep credentials, evaluator IDs and chat links out of screenshots.
