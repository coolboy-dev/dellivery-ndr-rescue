# Free Render deployment checklist

The [Blueprint](../render.yaml) sets up one free Python web service in Singapore. The database is a free [Neon](https://neon.com) project, because Render's free database expires after 30 days and the live link has to stay up until 31 January. Neon's free plan doesn't expire, needs no card, and gives 100 CU-hours a month, shutting down after five idle minutes. On start the app runs the migrations, then starts Uvicorn with access logs off. `/healthz` checks the migrated database without calling the TMS or Gemini. Deploys are manual.

## Before creating anything

- [ ] Check the workspace, the resource names and the billing page. A workspace gets 750 free instance hours a month. Use one with no payment method, or one where you've confirmed overage costs nothing: a free compute plan doesn't stop bandwidth or build charges on its own. If Render shows any price above zero, stop.
- [ ] Deploy from a commit you've reviewed, on a Git host Render can reach. A local folder or ZIP can't be a Blueprint source, and the competition needs a public GitHub repository created after the brief unlocked anyway.
- [ ] Read the Blueprint plan before you apply it. Don't take over an unrelated resource that happens to have the same name. Leave automatic Blueprint sync and preview apps off.
- [ ] Check [Render's free limits](https://render.com/docs/free). A web service sleeps after 15 minutes with no traffic and can take about a minute to wake. Polling, recovery and reminders wait while it sleeps. Don't add a keep-alive pinger without changing the worker first: the worker queries the database every five seconds while awake, which keeps Neon running, and at 0.25 CU that would use up the 100 CU-hours in about 17 days. Test a cold start before you submit.
- [ ] In Neon, create the project in AWS Singapore if it's offered, cap compute at 0.25 CU and copy the direct (unpooled) connection string. It already includes `sslmode=require`. Never paste it into a chat, into Git or into a screenshot.

## Configuration

Choose New, then Blueprint, with the reviewed repository and `render.yaml`. Type the values below only into Render's secret prompts. To change them later, use the service's Environment tab and redeploy, because Render ignores `sync: false` entries when it resyncs.

| Setting | Value to supply privately |
| --- | --- |
| DATABASE_URL | The Neon direct connection string. |
| TMS_VAULT_KEY | One stable Fernet key generated as in the README. Store a private backup. |
| TMS_API_KEY | The owner's dedicated test tenant, used for the desk. |
| OPS_USER and OPS_PASSWORD | Separate desk login with a strong unique password. |
| GEMINI_API_KEY | A restricted Gemini key on a free-tier project with billing disabled. |

You can change the Gemini model in the settings. If you want to run without a model, remove the Gemini secret from the Blueprint before the first deploy and say in the README that only the local rules are running. Don't enter a fake key.

The demo picker is off. The evaluator routes accept the bodies the brief specifies without a desk login, and a start request looks up its AWB directly. The live service has `POLL_ENABLED=true`, so the desk pulls in the owner tenant's open NDRs by itself; on 26 December that was about 2,000 cases within a few minutes. On a new tenant, check how many open NDRs it has and how much quota is left before you turn polling on. Other tenants never show up on the desk.

## After startup

- [ ] Check HTTPS, `/healthz` (200), `/ops` (401 without the login) and `POST /demo/LOCAL-001` (404), and that the desk works once you sign in.
- [ ] Repeat the [live checks](../README.md#live-checks-on-25-december-2026) and read each shipment back from the owner's TMS yourself. Only record evidence with keys and links removed.
- [ ] Open the site from outside your own accounts, including straight after a cold start. Keep keys, evaluator IDs and chat links out of screenshots.
