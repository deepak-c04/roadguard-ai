# RoadGuard AI

RoadGuard AI is an original, local-first MVP for coordinating incident reports. It gives a public report a bounded six-specialist review, records each handoff, requests real Google Routes data only when the reporter supplies an explicit destination, and keeps every public alert behind a human approval gate. Synthetic incidents and four simulated delivery channels make the interaction demonstrable without pretending an external service acted.

## Problem statement

Accident reports arrive with incomplete evidence, while traffic teams need a traceable way to assess what is known, ask an authorized officer to verify it, understand route options, and prepare timely public guidance. An automated system must not turn an unverified report into an official fact, invent route conditions, or broadcast a warning without an accountable human decision.

## Solution

The React/Vite operator console submits a report to FastAPI. A bounded coordinator passes structured evidence between six specialist agents. When configured, each specialist is a server-side Google ADK `LlmAgent` backed by Gemini. Real tool integrations persist records in SQLite and optionally Firestore, verify Firebase Auth ID tokens and custom claims, and call Google Routes API for an explicit origin/destination pair only after authorized police verification. Google Maps Static imagery is fetched by the backend, keeping its restricted key out of browser code. The UI displays the handoff plan, tool input/output, observation, and state. Human actions are gated and audited. Demo mode is labelled and uses synthetic data.

## Local run

Requirements: Node.js 20+, Python 3.11+ (tested here on Python 3.14), and network access to install packages.

```bash
npm install
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
```

The app runs without cloud credentials in `demo` mode. Keep the UI on `localhost`; a demo is not an emergency service.

Terminal 1:

```bash
ROADGUARD_CORS_ORIGINS=http://127.0.0.1:15173 ROADGUARD_DB_PATH=./roadguard.db .venv/bin/uvicorn backend.main:app --reload --host 127.0.0.1 --port 18731
```

Terminal 2:

```bash
VITE_API_BASE=http://127.0.0.1:18731 npm run dev -- --host 127.0.0.1 --port 15173
```

Open http://127.0.0.1:15173. Select **Run demo flow** to create the synthetic Hyderabad incident. Inspect all six agent handoffs and the tool traces, approve the simulated alert, and resolve the demo incident. Nothing is broadcast.

## Credentials and service setup

All secrets are backend-only. Never use `VITE_*` variables for credentials and never paste secret values into a chat, issue, commit, or browser console. The checked-in `.env.example` contains variable names only; keep the real `.env` untracked.

Set the following locally in `.env` when you are ready:

- `GEMINI_API_KEY`: Gemini key for server-side Google ADK agents. If your setup uses `GOOGLE_API_KEY`, the backend accepts that name too.
- `GOOGLE_MAPS_API_KEY`: server-side Google Routes API key, restricted to Routes API and Maps Static API with a suitable server/IP restriction. The frontend never sees it.
- `FIREBASE_PROJECT_ID`: Firebase project ID.
- `GOOGLE_APPLICATION_CREDENTIALS`: local path to a Firebase service-account JSON or use Application Default Credentials. Never commit the JSON file.
- `ROADGUARD_DB_PATH`: optional SQLite file path.
- `ROADGUARD_CORS_ORIGINS`: comma-separated trusted frontend origins. Keep the defaults for local Vite; replace with the exact HTTPS deployment origin when hosting.

Enable Firebase Authentication and Firestore in the project. Assign custom claims such as `traffic_police: true` for verification/resolution and `alert_approver: true` for alert approval. The API verifies tokens server-side and checks revocation. The local synthetic-demo approval is an explicitly non-authoritative demo review; actual reports require an authorized Firebase claim. No real alert dispatch connector exists in this MVP.

After setting credentials, restart the backend. `/api/health` reports configuration presence, not proof that a call succeeded. Confirm live service behavior by submitting a synthetic report, inspecting its trace and verifying the requested external response. Do not use real emergency details in a demo.

## Agent architecture

See [docs/architecture.md](docs/architecture.md) for the handoff diagram, limits, tool gates, and safety invariants. Repository provenance and reuse decisions are in [docs/repository-audit.md](docs/repository-audit.md).

## API

- `GET /api/health` — reports configured integrations and confirms external dispatch is disabled.
- `GET /api/incidents` and `GET /api/incidents/{id}` — read persisted incidents.
- `POST /api/reports` — validate and persist a public report, then run the bounded workflow.
- `POST /api/demo/run` — create a synthetic demo incident. Agent outputs are explicitly simulations.
- `POST /api/incidents/{id}/verify` — requires a valid Firebase token with the traffic-police claim.
- `POST /api/incidents/{id}/approve-alerts` — records human approval; live incidents require a Firebase approver claim. Does not publish.
- `POST /api/incidents/{id}/resolve` — records resolution; live incidents require a Firebase traffic-police claim.

FastAPI's interactive schema is at http://127.0.0.1:18731/docs.

## Checks and demo video

```bash
npm run build
.venv/bin/python -m unittest discover -s backend/tests -v
```

The 3:29 desktop-only local app walkthrough is [outputs/roadguard-demo.mp4](outputs/roadguard-demo.mp4). The 390 px phone layout was separately checked in the browser smoke run. The video was decoded end to end and contains only synthetic records and simulation labels.

## Scope and release

This is a prototype, not an emergency alerting service. Local SQLite is enabled by default; Firestore is an optional mirror. Google Maps Static imagery is served by the backend when the API key is configured. Google Routes responses are only shown when the API key is configured and an explicit destination is provided. The fallback schematic is not a live map. No channel publishes or dispatches official alerts.

## No-cost demo deployment

**Current status:** no hosted service is deployed, and this checkout has no Gemini, Maps/Routes, or Firebase credentials configured; live service calls are unverified. Render sign-in was unavailable, and Cloudflare is not a drop-in host for this checkout: deploying there requires replacing SQLite persistence with D1 and verifying/migrating the Firebase Admin and Google ADK runtime integrations. No Cloudflare resources or billing settings were changed. See [submission hosting assessment](SUBMISSION.md#release-status) for the official documentation and exact constraints.

The included [Render Blueprint](render.yaml) selects Render's Free web service plan and builds the React UI and FastAPI backend into one container. It does not add a database, attach a disk, configure secrets, or enable billing. Render Free web services sleep after 15 minutes idle and use ephemeral filesystems; SQLite records can disappear on restart, redeploy, or sleep. Treat it only as a synthetic demo. For durable hosted records, configure Firebase/Firestore separately and keep its server credentials out of GitHub. Live Google/Gemini usage can incur external API costs, so this blueprint leaves those integrations unconfigured.

To deploy, connect the public GitHub repository to Render, choose **New → Blueprint**, select the repository, and keep the `free` plan from `render.yaml`. Do not add paid resources or a payment method. Live integrations remain unavailable until an operator adds restricted credentials in Render's environment settings and verifies successful calls.
