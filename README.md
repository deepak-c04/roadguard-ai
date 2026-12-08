# RoadGuard AI

RoadGuard AI is an original, local-first MVP for coordinating incident reports. It gives a public report a bounded six-specialist review, records each handoff and its evidence provenance, and requests Google Routes only after authorized traffic-police verification, explicit confirmation of the reported map pin, and a supplied destination. Public alert drafts stay behind a successful safety review and authorized human approval. Authorized traffic police can verify or reject a report; rejection clears routes and prior approvals and is recorded against the report revision. Synthetic incidents and four simulated delivery channels make the interaction demonstrable without pretending an external service acted.

## Problem statement

Accident reports arrive with incomplete evidence, while traffic teams need a traceable way to assess what is known, ask an authorized officer to verify it, understand route options, and prepare timely public guidance. An automated system must not turn an unverified report into an official fact, invent route conditions, or broadcast a warning without an accountable human decision.

## Solution

The React/Vite operator console submits a report to FastAPI. A bounded coordinator passes structured evidence between six specialist agents. When configured, each specialist is a server-side Google ADK `LlmAgent` backed by Gemini. Real tool integrations persist records in SQLite and optionally Firestore, verify Firebase Auth ID tokens and custom claims, and call Google Routes API only after authorized police verification, police confirmation of the reported coordinates, and an explicit origin/destination pair. Model evidence must cite registered source IDs; unknown references stop downstream work. Google Maps Static imagery is fetched by the backend, keeping its restricted key out of browser code. The UI displays the handoff plan, tool input/output, observation, and state. Route cards appear only for accepted live Google Routes responses; the map says whether real imagery loaded or the schematic fallback remains. Police review includes verify and reasoned reject actions. Alert previews adapt to the selected incident, and speaker copy has a browser speech preview that does not broadcast. Demo mode is labelled and uses synthetic data.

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

Open http://127.0.0.1:15173. Use **Report Accident** for an explicitly synthetic local report or **Run demo flow** for the built-in Hyderabad sample. Inspect all six handoffs, review the status-only map, preview the incident-specific alert copy and browser speech, approve the simulated alert, and resolve the demo incident. Nothing is broadcast. Report coordinates are blank until entered; the built-in sample button fills fixed synthetic coordinates and is not a map picker or geocoder. Browser speech is a local preview only; the smoke test replaces the speech sink and does not verify physical audio output.

## Credentials and service setup

All credentials stay server-side. Never put service credentials in `VITE_*` variables or paste secret values into a chat, issue, commit, or browser console. The checked-in `.env.example` contains variable names only; keep the real `.env` untracked.

Set the following locally in `.env` when you are ready:

- `GEMINI_API_KEY`: Gemini key for server-side Google ADK agents. If your setup uses `GOOGLE_API_KEY`, the backend accepts that name too.
- `GOOGLE_MAPS_API_KEY`: server-side Google Routes API key, restricted to Routes API and Maps Static API with a suitable server/IP restriction. The frontend never sees it.
- `FIREBASE_PROJECT_ID`: Firebase project ID.
- `FIREBASE_WEB_API_KEY`: Firebase project's Web API key, used only by FastAPI to exchange an operator email/password for a short-lived Firebase ID token. Configure Firebase email/password sign-in and restrict the key to Firebase Authentication APIs.
- `GOOGLE_APPLICATION_CREDENTIALS`: local path to a Firebase service-account JSON or use Application Default Credentials. Never commit the JSON file.
- `ROADGUARD_DB_PATH`: optional SQLite file path.
- `ROADGUARD_CORS_ORIGINS`: comma-separated trusted frontend origins. Keep the defaults for local Vite; replace with the exact HTTPS deployment origin when hosting.

Enable Firebase email/password Authentication and Firestore in the project. Assign custom claims such as `traffic_police: true` for verification/rejection/resolution and `alert_approver: true` for alert approval. The operator form sends credentials only to FastAPI, which exchanges them with Firebase over HTTPS and returns a short-lived ID token; the browser keeps that token in page memory only, never local storage. The API verifies token revocation and claims on every protected operation. Login is rate-limited. The local synthetic-demo approval is an explicitly non-authoritative demo review; actual reports require an authorized Firebase claim. No real alert dispatch connector exists in this MVP.

After setting credentials, restart the backend. `/api/health` reports configuration presence, not proof that a call succeeded. Confirm live service behavior by submitting a synthetic report, inspecting its trace and verifying the requested external response. Do not use real emergency details in a demo.

## Agent architecture

See [docs/architecture.md](docs/architecture.md) for the handoff diagram, limits, tool gates, and safety invariants. Repository provenance and reuse decisions are in [docs/repository-audit.md](docs/repository-audit.md).

## API

- `GET /api/health` — reports configured integrations and confirms external dispatch is disabled.
- `GET /api/incidents` and `GET /api/incidents/{id}` — read persisted incidents.
- `POST /api/reports` — validate and persist a public report, then run the bounded workflow.
- `POST /api/demo/run` — create a synthetic demo incident. Agent outputs are explicitly simulations.
- `POST /api/auth/login` — exchange an operator's Firebase email/password for a short-lived ID token; returns 503 until Firebase Admin and the backend-only Web API key are configured.
- `POST /api/incidents/{id}/verify` — requires a valid Firebase token with the traffic-police claim; `confirm_reported_pin: true` is required before routing may use the reported coordinates.
- `POST /api/incidents/{id}/reject` — requires a traffic-police Firebase claim and an 8–500 character reason; rejects the report, invalidates routes/approval, and records an audit trace.
- `POST /api/incidents/{id}/approve-alerts` — records human approval only after public incidents pass police verification and safety review; does not publish.
- `POST /api/incidents/{id}/resolve` — records resolution; live incidents require a Firebase traffic-police claim.

FastAPI's interactive schema is at http://127.0.0.1:18731/docs.

## Checks and demo video

```bash
npm run build
.venv/bin/python -m unittest discover -s backend/tests -v
```

The suite combines 16 workflow checks, 16 serverless-adapter checks and 18 synthetic adversarial/race checks (50 total). It covers Firebase login gating, traffic-police-only rejection, no-secret/no-network behavior, fixed model/provider routing and output bounds, synthetic-only hosted AI, exclusion of Google ADK from Vercel runtime dependencies and the hosted demo path, no-retry/no-fallback handling when the pinned route fails, database migration/error fail-closed behavior, shared quota logic, evidence provenance, duplicate intake under concurrency, route response freshness, timeout handling, idempotent actions, approval bypass and report/evidence revision binding. All external-service boundaries are mocked; no live Neon, Firebase, AI Gateway, Maps, or alert channel is used.

### Local judge walkthrough

For an isolated browser run, start FastAPI with a fresh local SQLite file and no cloud credentials. Run the API and Vite in separate terminals; use a third terminal for the browser smoke:

**Terminal 1 — API**

```bash
ROADGUARD_DB_PATH=work/judge-flow.sqlite3 ROADGUARD_CORS_ORIGINS=http://127.0.0.1:15174 .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 18741
```

**Terminal 2 — UI**

```bash
VITE_API_BASE=http://127.0.0.1:18741 npm run dev -- --host 127.0.0.1 --port 15174
```

**Terminal 3 — browser walkthrough**

```bash
npm run smoke:judge
```

The smoke uses a real local browser, Vite, FastAPI and SQLite; it fills only a synthetic report, checks report validation and duplicate handling, six-specialist traces, map/service status, auth rejection, simulation-only approval/resolution, and zero external requests. Its browser speech API is a test stub: it verifies the UI action and preview status, not actual audio playback. It requires Playwright and Google Chrome at `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`. Use a fresh database filename for repeat runs because the demo quota is persisted. The test does not verify live Firebase, Gemini, Maps/Routes, or alert delivery.

### Adversarial incident evaluation

Command: `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v` (18 scenarios; all passed in the latest full-suite run). Each blocked decision is recorded with the agent/gate name, state, and reason in the incident trace.

| Synthetic scenario | Measured result |
| --- | --- |
| Conflicting reports at the same coordinates | PASS — kept as separate unverified public claims; review blocked until police verification. |
| Missing coordinates and ambiguous location text | PASS — missing coordinates rejected with 422; ambiguous report pin could not reach Routes without explicit officer confirmation. |
| Exact duplicate report | PASS — returned existing incident with HTTP 200; duplicate gate blocked reprocessing and did not add corroborating evidence. |
| Stale Routes response | PASS — returned route payload discarded; Alternative Route Planner marked blocked. |
| Unavailable Routes response carrying a route-shaped payload | PASS — payload discarded; no route shown and planner marked blocked. |
| Specialist timeout | PASS — timed-out agent and downstream work blocked; no additional model or Routes call. |
| Unknown evidence source ID | PASS — Accident Report Analyzer blocked; no downstream model, route, or approval decision relied on it. |
| Alert-approval bypass attempt | PASS — public incident approval returned 409 before verification and again when safety review was failed, even with an alert-approver claim. |
| Concurrent exact report posts | PASS — one 201 created the incident, one 200 reused it; one record and one duplicate receipt remained. |
| Duplicate arriving during the original workflow save | PASS — the original save preserved the duplicate count and trace receipt. |
| Concurrent verification requests and replay | PASS — one workflow/Routes call ran; the concurrent request returned 409 while processing; a later replay returned the completed result without another route call. |
| Out-of-version Routes payload | PASS — response request ID/version mismatch discarded the route and marked the tool step blocked. |
| Concurrent approval replay | PASS — one simulated approval timestamp was recorded; the second request replayed it with `published=false`. |
| Repeated resolution | PASS — same-note replay preserved the original timestamp; a different note returned 409. |
| Public report mutation methods | PASS — `PUT` and `PATCH /api/incidents/{id}` both returned 405. |
| Report facts changed after verification/approval | PASS — fingerprint mismatch invalidated police attestation, route evidence and prior approval; alert approval returned 409 until fresh verification. |
| Route evidence changed after review | PASS — approval replay returned 409 because the route/evidence digest no longer matched the safety review binding. |
| Report changed during mocked Routes request | PASS — returned route payload was discarded before persistence; incident remained unverified and trace showed the blocked revision guard. |

Exact duplicate detection uses normalized full-report equality within a 15-minute window and skips resolved incidents; near-duplicate clustering is not implemented. This avoids treating similar-looking reports or later incidents as the same event without stronger identifiers.

### Judge pack

**30-second pitch:** RoadGuard AI turns fragmented accident reports into a traceable, human-governed workflow. Six specialist agents assess registered evidence; explicit police verification and reported-pin confirmation gate routes; a safety review gates public incident approval; alert dispatch stays disabled. The demo uses synthetic incidents and labels every simulated action.

**Three-minute reliable demo:**

1. **0:00–0:25:** Open the local console. State that the incident and channel cards are synthetic/simulated.
2. **0:25–1:15:** Click **Run demo flow**. Expand the timeline to show plan/input/output/observation, then scroll all six specialists. Point out the blocked route gate because the report has no authorized verification or confirmed pin.
3. **1:15–1:55:** Show the Firebase-disabled verification panel and explicit **Confirm reported pin** checkbox. Click **Review & approve** on the synthetic case, then **Resolve**. The demo approval is recorded as simulated; nothing is sent.
4. **1:55–2:35:** Run `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v`; summarize the 18 passing hostile/race cases and their named blocked decision traces.
5. **2:35–3:00:** Report the 45-test backend pass and UI build. State that live Google credentials, live route calls, alert dispatch, and hosting are absent.

**Evidence-backed differentiators:**

- The tracked hosted-mode browser smoke rendered all six specialist handoffs and the hosted privacy notice at 1440 px and 390 px, with zero page errors or non-local requests.
- Tests enforce registered evidence IDs, police verification plus pin confirmation before Routes, and 409 approval blocks before verification or after a failed review.
- Officer attestation, route evidence and approval replay are tied to report/evidence revision digests; synthetic mutation tests confirm stale routes and approvals are invalidated and fresh verification is required.
- Tests show that duplicate reports are not independent corroboration, stale/unavailable routes are discarded, and a specialist timeout prevents downstream model/route work.

**Likely judge questions:**

- *Is this connected to real traffic or alerts?* No. There are no configured Google/Firebase credentials, live calls, deployment, traffic feed, or alert publisher in this evidence. Four alert cards are simulation previews.
- *How does it handle conflicting or fabricated evidence?* Conflicting reports remain separate unverified claims; exact duplicates within 15 minutes are not counted twice; unknown evidence IDs stop downstream decisions. Only authorized police verification and pin confirmation can unlock route requests, and an authorized human review is required before an incident alert can be approved.

**Limitations:** No live services, deployment, independent traffic feed, or alert dispatch. Duplicate matching is exact normalized equality within 15 minutes, not fuzzy clustering. Source-ID validation checks provenance references but cannot guarantee every model sentence is semantically true; human review remains necessary. Current route acceptance is limited to a successful live API response; tests use mocks.

### Hosted-mode browser smoke (local mocks)

This browser smoke emulates the Vercel `VERCEL=1` UI state on localhost. The ASGI harness clears service credentials, stubs AI generation and uses an in-memory persistence adapter; its trace labels both as simulations. It creates only the built-in synthetic incident and blocks browser requests to non-local origins. After `npm run build`, start two terminals:

Terminal 1:

```bash
.venv/bin/python scripts/hosted-mode-smoke-server.py
```

Terminal 2:

```bash
node scripts/hosted-mode-smoke.mjs
```

Verified result: page HTTP 200; hosted NVIDIA prompt/output disclosure visible; report control disabled and public report API returned 403; all six specialist handoffs rendered and the sixth was reachable at 390 px; pin-confirmation control visible and disabled without Firebase; the demo approval returned `published=false` and `simulation_only`; synthetic resolution recorded; no horizontal overflow at 1440 px or 390 px; zero browser errors and zero non-local request origins. Screenshots are written to the ignored `work/hosted-mode-smoke/desktop.png` and `work/hosted-mode-smoke/mobile-390.png`. This is a local mock run, not a Vercel deployment or live Gateway/Neon call.

### Keyboard and responsive accessibility smoke

This targeted local browser pass checks the operator workflow at 1440 px and 390 px using the credential-cleared local mock server. Start `.venv/bin/python scripts/hosted-mode-smoke-server.py`, then run `node scripts/accessibility-smoke.mjs`. It uses keyboard Tab/Enter/Shift+Tab/Escape for mobile drawer open/close and focus return, synthetic incident selection, review/approval and resolution. It checks visible focus on menu, primary action, incident row, approval and resolve controls; sample text contrast ratios; and horizontal overflow. Measured text ratios were 5.66:1 for the command navigation label, 6.11:1 for the page description, 5.40:1 for the authority note, 7.76:1 for pin confirmation, 8.85:1 for the approval button and 8.05:1 for resolve at both tested widths. Primary action and alert-approval keyboard focus also outlines their containing action row in teal, so the focus treatment remains visible over the filled buttons. Both viewports measured equal document and viewport widths, with zero browser errors and zero non-local origins. The run confirmed the Firebase verification input, pin confirmation and verify action remain disabled without Firebase configuration; the accessible control name is present. This is a focused sample, not a full WCAG conformance audit. It exercises only synthetic incidents and local mocked AI/persistence; it does not send a real alert or call external services.

The 3:11 desktop walkthrough is [outputs/roadguard-demo.mp4](outputs/roadguard-demo.mp4). It was recorded from source commit `a8b845e97a6a2ad9941ab28f7d0741b56beb5cb2` using only the local credential-cleared server and synthetic data. It shows duplicate-report replay, all six specialist traces, the police-verification route gate, simulation-only approval and resolution, and honest unavailable-service status. The later backend evidence-revision audit is covered by tests; it is not demonstrated in the footage. The video contains no live model, Maps, Firebase, traffic, alert, or hosted request. The 390 px phone layout was separately checked in the browser smoke run.

To reproduce the recording (requires the local Python/npm dependencies, Playwright Chromium, Chrome at `/Applications/Google Chrome.app`, and `ffmpeg`), run these in separate terminals:

```bash
.venv/bin/python scripts/demo-recording-server.py
node scripts/record-demo-video.mjs
```

The server clears service credentials and creates a fresh SQLite database under ignored `work/demo-recording/`; the browser script rejects non-local requests and fails on page errors. The capture writes an intermediate WebM under `work/` and refreshes the MP4 under `outputs/`.

Verified media: `ffprobe` reports H.264, 1440×960, 25 fps, 191.28 seconds (3:11), 4,125,438 bytes. `ffmpeg -v error -i outputs/roadguard-demo.mp4 -f null -` completed with no decode errors. Start, middle and end frames were extracted and visually inspected; the app and honest status labels are legible throughout.

## Scope and release

This is a prototype, not an emergency alerting service. Local SQLite is enabled by default; Firestore is an optional mirror. Google Maps Static imagery is served by the backend when the API key is configured. Google Routes responses are only shown when the API key is configured, traffic police have confirmed the reported pin, and an explicit destination is provided. The fallback schematic is not a live map. No channel publishes or dispatches official alerts.

## Vercel + Neon deployment adapter

This branch adds a deployable adapter, but **no Vercel project, Neon database, secrets, deployment, or live inference request has been created or verified**. The Vercel account was previously observed signed in on Hobby; its unrelated `groupcarbuyingindia` project must remain untouched. Vercel's Project Root Directory is `./` (repository root), Framework Preset is `FastAPI`, Build Command is `npm run build`, and Output Directory stays unset. The checked-in [vercel.json](vercel.json) enables Fluid Compute and sets the function request limit to 180 seconds. The React/Vite output is served as FastAPI static assets and promoted to Vercel's CDN.

Create any resources only after reviewing this branch. Use Vercel Hobby and a Neon Free project, and stop if the UI presents a paid plan, payment step, trial, top-up, or billing enablement. Current official sources list Neon Free at 100 CU-hours and 1 GB database storage per project; compute scales to zero while idle and the Free project suspends when its included compute is exhausted. Neon documents 5 GB monthly outbound transfer on its Free offer. Verify today's [Neon Free plan details](https://neon.com/blog/neon-free-plan-1-gb-per-project) before setup because quotas can change. The adapter expects a Neon pooled Postgres connection URL in `DATABASE_URL`, stored as a server-only Vercel environment secret.

Deployment variables:

- `DATABASE_URL` — required Neon pooled Postgres URL. The idempotent schema in [001_neon.sql](backend/migrations/001_neon.sql) creates incident and quota tables at application startup.
- `ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED=true` — required explicit operator gate. Set it only after checking that `nvidia/nemotron-3.5-lightning-free` is still marked Free and turning off AI Gateway's **Fallback to Vercel Keys** setting. Vercel provides `VERCEL_OIDC_TOKEN`; no API key is stored. The request pins that exact model and uses `providerOptions.gateway.only: ["nvidia"]`; there is no alternate model/provider path. The code cannot override an account-level Vercel Keys setting, so do not enable the gate until that setting is verified off.
- `FIREBASE_PROJECT_ID` and `FIREBASE_SERVICE_ACCOUNT_JSON` — optional server-only Firebase Admin credentials for token verification. The local file path `GOOGLE_APPLICATION_CREDENTIALS` remains supported locally. Firebase credentials are not present in this checkout.
- `GOOGLE_MAPS_API_KEY` — optional backend-only Maps/Routes key. It is absent here, and those live calls remain unverified. Routes also require an authorized traffic-police verification that explicitly confirms the reported pin and a supplied destination.
- `ROADGUARD_CORS_ORIGINS` — optional trusted origins; same-origin Vercel requests need no added origin.
- Leave `GEMINI_API_KEY` unset on Vercel. The serverless dependency file `requirements.txt` omits Google ADK; local `backend/requirements.txt` retains Google ADK and direct Gemini behavior. Vercel uses the documented OpenAI-compatible AI Gateway REST surface instead.

The selected Free NVIDIA route logs prompts and outputs for product improvement, prohibits sensitive input, and is explicitly trial/demo-only rather than production or business-critical. Therefore hosted AI is restricted to the fixed built-in synthetic accident fixture; the Vercel UI displays a notice and disables report intake, and `POST /api/reports` returns 403 before any database write or model call. Do not enter real accident reports, names, plate numbers, or other sensitive details in the hosted app. Local SQLite/Gemini development behavior is preserved. The hosted demo is bounded to 5 demo runs per day globally and per caller (at most 30 model calls), with a burst cap of 2 demo runs per minute globally and per caller. Reports and map/verification APIs have daily global/caller caps and global/per-caller burst caps. Quotas are stored in Neon so serverless instances share the limits; storage/limiter errors fail closed. These application caps do not control Vercel's own plan quotas.

The current local Python `site-packages` footprint is about 492 MB, including Google ADK and its Google client dependencies, close to Vercel's standard 500 MB uncompressed Python function limit. The Vercel requirements intentionally omit ADK; hosted inference uses `httpx` and the pinned Gateway endpoint while local Google ADK remains intact. Vercel's official FastAPI documentation allows up to 500 MB for a Python function, but the exact packaged bundle has not been built by Vercel; check the deployment size before serving traffic and do not opt into a paid/beta larger function path.

The existing `render.yaml` remains an optional historical Free demo manifest; no Render service was created. Cloudflare Workers/D1 were removed from this deployment plan and are not used or re-enabled.

## No-cost deployment status

Vercel/Neon deployment is **not yet attempted**. This adapter branch must first pass the local suite, then be reviewed before any resource-creation step. No Google credentials were configured; Maps/Routes, Firebase Auth/Firestore, and hosted inference have not been called. Official-alert publishing remains disabled, and all four alert channels remain simulations.
