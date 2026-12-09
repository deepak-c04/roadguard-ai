# RoadGuard AI
RoadGuard turns incomplete accident reports into an evidence-traced response; authorized police verification gates routes, and a human must approve alerts.

## Problem statement

Accident reports arrive with incomplete evidence, while traffic teams need a traceable way to assess what is known, ask an authorized officer to verify it, understand route options, and prepare timely public guidance. An automated system must not turn an unverified report into an official fact, invent route conditions, or broadcast a warning without an accountable human decision.

## Solution

The React/Vite operator console submits a report to FastAPI. A bounded coordinator passes structured evidence between six specialist agents. When configured, each specialist is a server-side Google ADK `LlmAgent` backed by Gemini. Real tool integrations persist records in SQLite and optionally Firestore, verify Firebase Auth ID tokens and custom claims, and call Google Routes API only after authorized police verification, police confirmation of the reported coordinates, and an explicit origin/destination pair. Model evidence must cite registered source IDs; unknown references stop downstream work. A no-cost Google Maps Demo Key can render a real browser map for prototyping; its public key is visibly limited to that demo purpose. A separate server-side key can power Google Routes, while a Maps Static key is optional and requires billing. The UI displays the handoff plan, tool input/output, observation, and state. Route cards appear only for accepted live Google Routes responses; the map says whether real imagery loaded or the schematic fallback remains. Police review includes verify and reasoned reject actions. Alert previews adapt to the selected incident, and speaker copy has a browser speech preview that does not broadcast. Demo mode is labelled and uses synthetic data.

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

## Feature availability board

The top of the operator console shows nine feature cards: report intake, six-agent analysis, police verify/reject, traffic map, alternative routes, alert channels, incident resolution, duplicate assistance, and incident records/API. Each card shows the current environment state and opens its related controls or explains why the action is unavailable. The board distinguishes configured-but-unverified services from unavailable services, shows the reason when AI work failed, labels the map fallback as a schematic, and keeps route and police gates visible. Hosted mode disables public report intake and accepts only its built-in synthetic demo sample. Alert previews never dispatch to external channels.

## Optional local Ollama inference

For an opt-in local inference with the built-in sample, install Ollama and the pinned `qwen3.5:9b` model, confirm it is listening on loopback with `ollama list`, and set `ROADGUARD_LOCAL_OLLAMA_ENABLED=true` in the backend `.env`. The app calls only `http://127.0.0.1:11434/api/chat`; it ignores proxy variables, follows no redirects, and does not support a configurable remote Ollama URL. Keep Ollama bound to `127.0.0.1` (its default); do not expose port 11434 to a network. The official local API accepts a JSON schema in `format` and documents loopback as the default bind address ([chat API](https://docs.ollama.com/api/chat), [structured outputs](https://docs.ollama.com/capabilities/structured-outputs), [local FAQ](https://docs.ollama.com/faq)).

This opt-in sends only the exact bundled synthetic report and makes exactly one bounded inference for Accident Report Analyzer. The other five specialist handoffs stay clearly labeled deterministic follow-ups. The model output must cite registered evidence IDs and keep `needs_review=true`; a timeout, invalid response, unsupported citation, or other failure stops downstream work without retry or remote fallback. Police verification, route requests, public report intake and alert dispatch are not enabled by this local AI option. Vercel/hosted mode ignores it.

Offline diagnosis of the first 2026-12-08 attempt found an adapter defect before any Ollama HTTP request: the workflow omitted the report fingerprint required by the adapter's exact-fixture preflight, so `generate_local_ollama()` raised `RuntimeError` before opening its HTTP client. The daemon log had no matching request at that time. The old failure trace's `inference_count: 1` was written by the exception handler before HTTP and did not prove an inference; failed traces now record only `tool_attempted`. The fix passes the digest only to the backend preflight; the prompt remains built from the fixed fixture. A mocked end-to-end adapter regression covers the handoff. After that fix, exactly one real request to loopback Ollama returned HTTP 200 from `qwen3.5:9b`; its trace reports `done=true`, 238 output characters and 10.06 seconds. The incident stayed unverified with zero routes; five follow-up agents were simulated and no alert was published. No hosted AI, Gemini, Maps, Routes or Firebase request occurred.

## Credentials and service setup

All secrets stay server-side. Never put credentials for service accounts, Firebase Admin, Gemini, or server APIs in `VITE_*` variables or paste secret values into chat, issues, commits, or browser consoles. The Google Maps Demo Key is a separate, no-billing prototype key designed for browser use and is intentionally public; do not use a billing-enabled Maps key in the frontend. The checked-in `.env.example` contains variable names only; keep the real `.env` untracked.

Set the following locally in `.env` when you are ready:

- `GEMINI_API_KEY`: Gemini key for server-side Google ADK agents. If your setup uses `GOOGLE_API_KEY`, the backend accepts that name too.
- `ROADGUARD_LOCAL_OLLAMA_ENABLED`: optional `true` to allow the one-call, loopback-only `qwen3.5:9b` path for the built-in synthetic demo fixture. It is ignored in hosted mode.
- `GOOGLE_ROUTES_API_KEY`: server-side Google Routes `computeRoutes` key. Google's no-cost Maps Demo Key supports this API without billing, with a published limit of 100 requests/day per supported API; it is for prototyping and requires the account holder to accept Google's Demo Key terms. Store it only in local `.env` or Vercel's sensitive environment variables.
- `VITE_GOOGLE_MAPS_DEMO_KEY`: optional public Maps Demo Key for the browser Google map. This key is intentionally visible to browsers; use only Google's no-billing Demo Key, never a service-account or billing-enabled secret. It is limited to prototyping (100 requests/day per supported API).
- `GOOGLE_MAPS_API_KEY`: optional server-side Maps Static API key for real map imagery. The no-cost Demo Key does not support Static Maps; Google's Static Maps setup requires billing. Leave this unset to avoid billing. The frontend never sees this server key.
- `FIREBASE_PROJECT_ID`: Firebase project ID.
- `FIREBASE_WEB_API_KEY`: Firebase project's Web API key, used only by FastAPI to exchange an operator email/password for a short-lived Firebase ID token. Configure Firebase email/password sign-in and restrict the key to Firebase Authentication APIs.
- `GOOGLE_APPLICATION_CREDENTIALS`: local path to a Firebase service-account JSON or use Application Default Credentials. Never commit the JSON file.
- `ROADGUARD_DB_PATH`: optional SQLite file path.
- `ROADGUARD_CORS_ORIGINS`: comma-separated trusted frontend origins. Keep the defaults for local Vite; replace with the exact HTTPS deployment origin when hosting.

Enable Firebase email/password Authentication and Firestore in the project. Assign custom claims such as `traffic_police: true` for verification/rejection/resolution and `alert_approver: true` for alert approval. The operator form sends credentials only to FastAPI, which exchanges them with Firebase over HTTPS and returns a short-lived ID token; the browser keeps that token in page memory only, never local storage. The API verifies token revocation and claims on every protected operation. Login is rate-limited. The local synthetic-demo approval is an explicitly non-authoritative demo review; actual reports require an authorized Firebase claim. No real alert dispatch connector exists in this MVP.

After setting credentials, restart the backend. `/api/health` reports configuration presence, not proof that a call succeeded. Routes stay unavailable until an authorized traffic-police account verifies the synthetic report, confirms the reported pin, and supplies an explicit destination. A real route response is then labeled as Google Routes data. Do not use real emergency details in a demo.

### Enable Google Routes without billing (optional)

Google offers a Maps Demo Key without billing for prototype use. It supports Google Maps JavaScript map rendering and Routes `computeRoutes` (not Route Matrix or Static Maps), with a 100-request daily limit per supported API; Google says it is not intended for production. The account holder must accept the Demo Key terms before Google issues a key. Review and accept them yourself at [Google's Maps Demo Key page](https://developers.google.com/maps/demo-key). Then add the same Demo Key to both server-side `GOOGLE_ROUTES_API_KEY` and browser-build `VITE_GOOGLE_MAPS_DEMO_KEY` (for Vercel, set each as a project environment variable and redeploy). The Maps JS key will be visible in the browser by design, so use only this no-billing demo key there. The map shows Google base imagery without live traffic; Routes still require authorized-police verification, confirmed pin and explicit destination. Static Maps imagery still requires a separate billing-enabled key. As of 2026-12-09, the account holder accepted the Demo Key terms and both variables are configured on the production project. A read-only browser check confirmed the Maps JavaScript API and map imagery load; no Routes request was made, so Routes remains unverified.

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

The suite combines 22 workflow checks, 20 serverless-adapter checks, 18 synthetic adversarial/race checks and 7 local Ollama adapter checks (67 total in this run). It covers Firebase login gating, traffic-police-only rejection, no-secret/no-network behavior, request-scoped Vercel OIDC, fixed model/provider routing and output bounds, synthetic-only hosted AI, exclusion of Google ADK from Vercel runtime dependencies and the hosted demo path, no-retry/no-fallback handling when a provider fails, local loopback and exact-fixture enforcement, the full local adapter path with mocked HTTP, database migration/error fail-closed behavior, shared quota logic, evidence provenance, duplicate intake under concurrency, route response freshness, timeout handling, idempotent actions, approval bypass and report/evidence revision binding. External-service boundaries are mocked in the automated suite. The hosted synthetic request failed at its first AI handoff. The first local attempt hit the missing-fingerprint preflight defect before HTTP; after fixing it, exactly one local synthetic inference succeeded. That run remained unverified, with zero Routes requests and no alert publication.

Run `npm run smoke:ui-controls` to check the navigation and approval controls with a local mocked API. It confirms the help section opens on desktop and mobile, failed/gated public incidents cannot be approved, and a synthetic demo can still record a simulation-only approval. The smoke makes no AI, database, or external-service calls.

To test the optional Google Maps JavaScript integration without a real key or Google network calls, run the local mock API with `ROADGUARD_CORS_ORIGINS=http://127.0.0.1:15175 .venv/bin/python scripts/hosted-mode-smoke-server.py`, start Vite with `VITE_API_BASE=http://127.0.0.1:18732 VITE_GOOGLE_MAPS_DEMO_KEY=demo-smoke-key npm run dev -- --host 127.0.0.1 --port 15175`, then run `npm run smoke:maps-demo` in a third terminal. The browser intercepts and stubs the Google script request, checks the selected synthetic incident marker and the “traffic not live” label, and makes no external network request.

### Local judge walkthrough

For an isolated browser run, start FastAPI with a fresh local SQLite file and no cloud credentials. Run the API and Vite in separate terminals; use a third terminal for the browser smoke:

**Terminal 1 — API**

```bash
ROADGUARD_LOCAL_OLLAMA_ENABLED=false ROADGUARD_DB_PATH=work/judge-flow.sqlite3 ROADGUARD_CORS_ORIGINS=http://127.0.0.1:15174 .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 18741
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
3. **1:15–1:55:** Show the sign-in configured/unverified verification panel and explicit **Confirm reported pin** checkbox. Explain that no officer account exists, so protected controls stay unavailable. Click **Review & approve** on the synthetic case, then **Resolve**. The demo approval is recorded as simulated; nothing is sent.
4. **1:55–2:35:** Run `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v`; summarize the 18 passing hostile/race cases and their named blocked decision traces.
5. **2:35–3:00:** Report the 67-test backend pass and successful production UI/API deployment. Explain that the first local attempt was stopped by a missing-fingerprint preflight defect before HTTP; the fix is covered by a mocked regression, then one local synthetic inference succeeded. Hosted inference still failed at its first handoff; no Routes request or alert publication followed the local run.

**Evidence-backed differentiators:**

- The tracked hosted-mode browser smoke rendered all six specialist handoffs and the hosted privacy notice at 1440 px and 390 px, with zero page errors or non-local requests.
- Tests enforce registered evidence IDs, police verification plus pin confirmation before Routes, and 409 approval blocks before verification or after a failed review.
- Officer attestation, route evidence and approval replay are tied to report/evidence revision digests; synthetic mutation tests confirm stale routes and approvals are invalidated and fresh verification is required.
- Tests show that duplicate reports are not independent corroboration, stale/unavailable routes are discarded, and a specialist timeout prevents downstream model/route work.

**Likely judge questions:**

- *Is this connected to real traffic or alerts?* No. The UI/API is deployed. Firebase Admin/Auth are configured, but no officer account or live Firestore operation is verified. Maps/Routes, a live traffic feed, and an alert publisher are unavailable. The hosted synthetic AI request failed closed. Four alert cards are simulation previews.
- *How does it handle conflicting or fabricated evidence?* Conflicting reports remain separate unverified claims; exact duplicates within 15 minutes are not counted twice; unknown evidence IDs stop downstream decisions. Only authorized police verification and pin confirmation can unlock route requests, and an authorized human review is required before an incident alert can be approved.

**Limitations:** Hosted UI/API is deployed, but hosted AI has not succeeded: one synthetic request failed at the first Gateway handoff and downstream agents stopped. One real local Ollama inference succeeded on the exact bundled synthetic fixture; it does not verify hosted Gemini or other external services. Firebase Admin/Auth are configured, but no officer account/claims or live Firestore operation has been verified. Google Maps/Routes credentials, independent traffic feeds and alert dispatch are unavailable. Duplicate matching is exact normalized equality within 15 minutes, not fuzzy clustering. Source-ID validation checks provenance references but cannot guarantee every model sentence is semantically true; human review remains necessary. Current route acceptance is limited to a successful live API response; automated tests use mocks.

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

Verified result: page HTTP 200; the overview banner distinguishes partial service configuration (with calls unverified) from an environment with no configured services; hosted NVIDIA prompt/output disclosure visible; report control disabled and public report API returned 403; all six specialist handoffs rendered and the sixth was reachable at 390 px; pin-confirmation control visible and disabled without Firebase; the demo approval returned `published=false` and `simulation_only`; synthetic resolution recorded; no horizontal overflow at 1440 px or 390 px; zero browser errors and zero non-local request origins. Screenshots are written to the ignored `work/hosted-mode-smoke/desktop.png` and `work/hosted-mode-smoke/mobile-390.png`. This is a local mock run, not a Vercel deployment or live Gateway/Neon call.

### Keyboard and responsive accessibility smoke

This targeted local browser pass checks the operator workflow at 1440 px and 390 px using the credential-cleared local mock server. Start `.venv/bin/python scripts/hosted-mode-smoke-server.py`, then run `node scripts/accessibility-smoke.mjs`. It uses keyboard Tab/Enter/Shift+Tab/Escape for mobile drawer open/close and focus return, synthetic incident selection, review/approval and resolution. It checks visible focus on menu, primary action, incident row, approval and resolve controls; sample text contrast ratios; and horizontal overflow. Measured text ratios were 5.66:1 for the command navigation label, 6.11:1 for the page description, 5.40:1 for the authority note, 7.76:1 for pin confirmation, 8.85:1 for the approval button and 8.05:1 for resolve at both tested widths. Primary action and alert-approval keyboard focus also outlines their containing action row in teal, so the focus treatment remains visible over the filled buttons. Both viewports measured equal document and viewport widths, with zero browser errors and zero non-local origins. The run confirmed the Firebase verification input, pin confirmation and verify action remain disabled without Firebase configuration; the accessible control name is present. This is a focused sample, not a full WCAG conformance audit. It exercises only synthetic incidents and local mocked AI/persistence; it does not send a real alert or call external services.

The current 3:42 desktop walkthrough is [outputs/roadguard-demo.mp4](outputs/roadguard-demo.mp4). It replays the saved successful local `qwen3.5:9b` result for the exact bundled synthetic report. The first specialist completed one inference; five following handoffs are simulated. The incident remains unverified, the route gate blocks, and all alert channels are previews. The video capture itself used only GET requests with local Ollama disabled; no inference ran during capture. It contains no hosted AI, Maps, Firebase, traffic feed or alert dispatch. The 390 px layout was separately checked in the browser smoke run.

The earlier 3:11 deterministic-only capture is preserved as [outputs/roadguard-demo-historical.mp4](outputs/roadguard-demo-historical.mp4). To replay the saved model result without another model call, first keep the ignored `work/ollama-one-shot.sqlite3` from the one-shot run, start `.venv/bin/python scripts/local-ai-replay-server.py`, then run `node scripts/record-local-ai-replay.mjs`. The replay server clears provider credentials and disables local Ollama; the browser script validates the stored one-call trace, uses GET requests only, and writes its capture under ignored `work/local-ai-evidence/`.

To reproduce the historical deterministic-only recording (requires the local Python/npm dependencies, Playwright Chromium, Chrome at `/Applications/Google Chrome.app`, and `ffmpeg`), run these in separate terminals:

```bash
.venv/bin/python scripts/demo-recording-server.py
node scripts/record-demo-video.mjs
```

The server clears service credentials and creates a fresh SQLite database under ignored `work/demo-recording/`; the browser script rejects non-local requests and fails on page errors. The capture writes an intermediate WebM and deterministic-only MP4 under ignored `work/demo-recording/`. It does not overwrite the current successful local-AI replay in `outputs/`.

Verified current media: `ffprobe` reports H.264, 1440×960, 25 fps, 222.44 seconds (3:42), 5,274,339 bytes. `ffmpeg -v error -i outputs/roadguard-demo.mp4 -f null -` completed with no decode errors. Start, middle and end frames were extracted and visually inspected; the nine-card status board, local model result, blocked route gate, disabled authority controls and simulation-only channels are legible.

## Scope and release

This is a prototype, not an emergency alerting service. Local SQLite is enabled by default; Firestore is an optional mirror. A Google Maps Demo Key can render a real browser base map without billing; the browser key is public and limited to this prototype. If it is absent or the API fails, the labeled schematic remains. Google Maps Static imagery is optional and requires a separate billing-enabled server key. Google Routes responses are only shown when the Routes key is configured, traffic police have confirmed the reported pin, and an explicit destination is provided. A no-cost Maps Demo Key can support Routes prototyping after the account holder accepts Google's terms; it does not enable Static Maps. No channel publishes or dispatches official alerts.

## Vercel + Neon deployment adapter

The app is deployed as an isolated Vercel Hobby project. Project Root Directory is `./` (repository root), Framework Preset is `FastAPI`, Build Command is `npm ci --include=dev && npm run build`, and Output Directory is unset. [vercel.json](vercel.json) enables Fluid Compute with a 180-second function limit. The React/Vite output is served by FastAPI. Production URL: [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app). Generated deployment URLs require Vercel authentication; the production alias is public.

Production persistence uses a temporary Neon Claimable Postgres database. `DATABASE_URL` is stored only in sensitive server-side configuration and ignored local env files. The unclaimed temporary database expires at `2026-12-11 14:16:46 UTC`; it is not durable production storage. No payment or paid plan was enabled. Local development still defaults to SQLite. The schema and shared global/caller request quotas are defined in [001_neon.sql](backend/migrations/001_neon.sql).

Hosted AI accepts only the fixed built-in synthetic accident fixture. The runtime token is received in Vercel's request-scoped `x-vercel-oidc-token` header and is not logged or returned. The code pins `nvidia/nemotron-3.5-lightning-free` with the NVIDIA-only allowlist and has no application fallback. Vercel currently lists the model as Free, but the NVIDIA provider logs prompts and outputs and labels it trial-only, not for production or business-critical use. The Hobby AI Gateway settings page exposes no team configuration; the BYOK view showed no provider keys. A single synthetic demo request was attempted after the root was healthy. Its first Gateway handoff failed with `RuntimeError`; the other specialists were blocked, Routes was not called and no alert was published. No successful hosted inference is claimed, and no credits or billing were activated. To make the hosted walkthrough usable despite that failure, **Run scripted simulation** uses a separate endpoint and the fixed sample, displays all six explicitly simulated agent steps, and makes no AI, Routes, or alert-dispatch call. This path is for demonstrating orchestration and UI behavior; it is not evidence of live AI or live routing.

Current production checks (2026-12-09): deployment `dpl_r5F22LVrw47DmvNpEnJFezbrVTHP` (READY) runs feature commit `43529bfbfafe09c49fdb83b468dee07202fc4607` at the public alias. Read-only GETs returned `/` 200, `/api/health` 200 with `ok=true, hosted=true`, and `/api/incidents` 200. One explicit POST to `/api/demo/simulate` returned 201 and created the built-in synthetic incident: all six handoffs were `simulated`, verification stayed `unverified`, routes remained empty, and no AI/Routes/alert-dispatch call was made. The incident list then contained nine records. A GET-only production browser check displayed the scripted action and disclosure, confirmed report intake disabled, and loaded the Google Maps base map; the map label says “no live traffic data.” Only the Google Maps JavaScript host was contacted, and there were no browser errors. API `maps=false` refers only to the separate Static Maps server endpoint; it does not mean the browser's Google Maps JavaScript map failed. No billing was enabled.

Firebase email/password Auth and a Firestore Standard database in Mumbai (`asia-south1`) are configured on the Spark no-cost plan. Firestore starts with production rules that deny direct client reads/writes. A dedicated server credential is stored as a sensitive Vercel variable with only Cloud Datastore User (Firestore data access) and Firebase Authentication Viewer (read-only Auth checks); no credential value is published. The health flag confirms that the Admin SDK initialized, but no Firestore read/write or Firebase login was exercised. No operator account or `traffic_police`/`alert_approver` custom claim was created, so protected actions remain unverified and must not be used as real police controls.

Other production status: `firebase=true`, `firebase_auth_login=true`, `gemini=false`, `maps=false` (Static Maps only), `routes=true` with status `configured_call_unverified`, and `vercel_ai_gateway=true` with status `ready_synthetic_demo_only`. `GOOGLE_ROUTES_API_KEY` is stored as a sensitive production variable; `VITE_GOOGLE_MAPS_DEMO_KEY` is intentionally public and contains only Google's no-billing prototype Demo Key. The browser map imagery is loaded, with a synthetic marker and no live traffic. No Routes call has been made; police verification, pin confirmation and explicit destination gates remain. `GOOGLE_MAPS_API_KEY` for Static Maps is unset; no billing was enabled. The hosted Gateway request failed with `RuntimeError`, so hosted inference remains unverified and there is no model/provider fallback. The separate hosted scripted walkthrough does not call AI. Public report intake intentionally returns 403. All four alert channels remain previews with no external dispatch.

The latest follow-up has 68 passing backend tests, a passing TypeScript/Vite build, hosted-mode and UI-controls browser smokes, and a passing desktop/mobile keyboard accessibility smoke. Detailed evidence is in [SUBMISSION.md](SUBMISSION.md). The one successful local Ollama request shown in the 3:42 clip used only the synthetic fixture, left it UNVERIFIED, and made no Routes or alert calls. The hosted test in this follow-up exercised only the scripted synthetic endpoint; no hosted model inference or Google Routes request was made.

Runtime environment names: `DATABASE_URL` (Neon); `ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED=true`; `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_API_KEY`, and `FIREBASE_SERVICE_ACCOUNT_JSON`; optional server-only `GEMINI_API_KEY`, `GOOGLE_ROUTES_API_KEY`, `GOOGLE_MAPS_API_KEY`, and `ROADGUARD_CORS_ORIGINS`; and optional public `VITE_GOOGLE_MAPS_DEMO_KEY` for the no-billing browser map. Store secrets in Vercel sensitive environment variables or ignored local `.env` files. The Demo Key is intentionally public and should be limited to Google's no-billing prototype key. Vercel runtime requirements include Firebase Admin for Firestore mirroring and Firebase ID-token checks, but exclude Google ADK; the Vercel handler never uses Gemini as a fallback. Never paste secrets into chat or commit them.

The existing `render.yaml` is a historical manifest; no Render service was created. Cloudflare Workers/D1 were not used or re-enabled. Do not use this hosted prototype for real incident operations.

Official references: [Vercel OIDC runtime header](https://vercel.com/docs/oidc), [Vercel AI Gateway settings](https://vercel.com/docs/ai-gateway/authentication-and-byok/byok#turn-off-fallback-to-vercel-keys), [NVIDIA model price and privacy](https://vercel.com/ai-gateway/models/nvidia/nemotron-3.5-lightning-free), and [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project).
