# RoadGuard AI — Team 2

**Theme:** Multi-Agent Collaboration
**Problem:** Accident reports contain incomplete evidence, but traffic response depends on verified facts, accurate route data, and timely coordination. Unchecked automation could broadcast a false alert or fabricate a diversion.
**Solution:** A local-first incident command console coordinates six specialist agents through typed evidence handoffs, a one-pass safety review, an authorized traffic-police verification gate, and human approval. It records tool inputs, outputs and observations and keeps external dispatch disabled.

## Deliverables

- [README and local run steps](README.md)
- [Agent architecture and safety flow](docs/architecture.md)
- [Repository provenance and reuse record](docs/repository-audit.md)
- [3:11 desktop demo video](outputs/roadguard-demo.mp4)

## Validation

- Tested source commit: `05f24bebcd2c9202884715cbe0248ef4291d0ae9` on `feat/vercel-neon-free-adapter` (subsequent commit contains only this submission-hash correction).
- `npm run build` — passed after revision-binding changes; Vite 8.4.1 produced the client bundle.
- `.venv/bin/python -m unittest discover -s backend/tests -v` — 50 tests passed (16 workflow + 16 serverless-adapter + 18 adversarial/race scenarios) on the updated local working tree. Five added workflow tests cover Firebase sign-in gating/token response/error handling and traffic-police-only rejection, audited state invalidation, idempotent replay, and terminal-state guards.
- `.venv/bin/python -m compileall -q backend app.py scripts/hosted-mode-smoke-server.py scripts/demo-recording-server.py`, `python3 -m json.tool vercel.json`, `node --check scripts/hosted-mode-smoke.mjs`, `node --check scripts/record-demo-video.mjs`, and `git diff --check` — passed.
- `node scripts/hosted-mode-smoke.mjs` with `.venv/bin/python scripts/hosted-mode-smoke-server.py` running — local `VERCEL=1` browser emulation passed. Hosted prompt/output disclosure visible; report control disabled; synthetic public report POST returned 403; six mocked handoffs rendered; pin-confirmation control visible and disabled without Firebase; approval returned `published=false` and `simulation_only`; synthetic resolution recorded; 1440 px and 390 px layouts had no horizontal overflow; sixth handoff reachable at 390 px; zero page errors or non-local request origins. AI/database adapters were local mocks; no live service call.
- `node scripts/accessibility-smoke.mjs` with `.venv/bin/python scripts/hosted-mode-smoke-server.py` running — passed at 1440 px and 390 px. Keyboard navigation opened/closed the mobile drawer, returned focus on Escape, selected pending synthetic incidents, approved simulation-only alerts, and resolved incidents. Visible focus was checked on navigation, primary, incident, approval and resolve controls; primary and approval focus also draws a measured 2 px teal boundary around its container; six sampled text contrast checks measured 5.40:1–8.85:1 at both widths; no horizontal overflow, browser errors or non-local requests. Verification controls remained named but disabled without Firebase configuration. This is a focused local accessibility smoke, not a complete WCAG audit or live-service test.
- `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v` — 18/18 synthetic adversarial/race cases passed, including concurrent duplicate intake, receipt-preserving writes, concurrent/replayed verification and approval, repeated resolution, route-version mismatch, fact-revision invalidation, and in-flight route-response discard.
- Local recording: `.venv/bin/python scripts/demo-recording-server.py` plus `node scripts/record-demo-video.mjs` — synthetic report, duplicate replay, six-agent timeline, blocked route gate, simulation-only approval and resolution; zero page errors and zero non-local request origins.
- `ffprobe` — H.264, 1440×960, 25 fps, 191.28 seconds (3:11), 4,125,438 bytes; `ffmpeg -v error -i outputs/roadguard-demo.mp4 -f null -` — full-file decode passed. Start (00:00:02), middle (00:01:48) and end frames were extracted and visually inspected.

The tests use deterministic simulation only in demo/test paths; adapter tests mock the external AI/DB boundaries and send no requests. The video was captured from source commit `a8b845e97a6a2ad9941ab28f7d0741b56beb5cb2`, before the backend-only revision-binding audit at the tested source commit above. It contains synthetic data and does not show a hosted Vercel request or demonstrate the later revision invalidation behavior.


### Local judge-checklist improvements (uncommitted)

The current local working tree is based on `1077d2e20f639717cccbdb95aecd990e0bc18e7c`; these follow-up changes are not committed or pushed. They add a backend-only Firebase email/password sign-in surface with short-lived in-memory UI tokens and claim checks; a traffic-police-only reject endpoint with reason, revision-bound audit trace, route/approval invalidation and replay protection; visible Report Accident / Traffic Police / Traffic Map / Alert navigation; unfilled coordinate inputs to prevent an assumed map pin; live route cards only for accepted Google Routes results; accurate loaded-map versus schematic labels; incident-specific simulated alert copy with a browser speech preview; and safer rejected/resolved UI states.

Validation on this local working tree: `.venv/bin/python -m unittest discover -s backend/tests -v` — 50 tests passed; `npm run build` — passed; `node --check scripts/local-judge-smoke.mjs` and `git diff --check` — passed. The reproducible browser smoke passed 18/18 checks; keyboard accessibility passed at 1440 px and 390 px; hosted-mode smoke passed with local AI/database mocks and zero external requests. Firebase sign-in and rejection paths are tested with mocked Firebase calls/role claims; no actual Firebase account was configured or used. No live AI, Maps/Routes API, hosted service, or alert channel was used. The local browser smoke command is `npm run smoke:judge` with the two servers and isolated database described in README.

The browser speech preview is not claimed as verified audio playback: the repeatable smoke replaces the browser speech sink. The built-in synthetic sample helper fills fixed demo coordinates only; this build has no map picker or geocoder. This worktree remains uncommitted and unpushed pending final review.

## Live-service status

Gemini, Google Maps/Routes, Firebase Auth and Firestore have real server-side integration code, but this checkout had no credentials configured. Their live calls have not been verified. No alert was published. Four alert channels remain simulations. Google Routes is not called before authorized traffic-police verification, explicit confirmation of the reported pin, and a user-supplied destination.

## Judge pack

### 30-second pitch

RoadGuard AI turns fragmented accident reports into a traceable, human-governed workflow. Six specialist agents assess only registered evidence, while explicit police verification and pin confirmation gate route requests, a safety review gates approval, and external alert dispatch remains disabled. The demo uses synthetic incidents and labels every simulated action.

### Three-minute demo path

1. **0:00–0:25 — State the problem and guardrails.** Open the local operator console. Point out the synthetic/demo status and the message that alert channels are previews only.
2. **0:25–1:15 — Run the synthetic case.** Select **Run demo flow**. Expand several timeline entries to show plan, input/output, observation and source ID. Scroll the six specialist handoffs; call out that the route gate blocks on absent police verification and no route was fabricated.
3. **1:15–1:55 — Show human controls.** Point to the Firebase-disabled police-verification panel and the explicit reported-pin checkbox. Show that channels are simulated and a demo approval records no dispatch.
4. **1:55–2:35 — Show the hostile cases.** Run `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v`. Summarize the conflicting-report, duplicate, stale-route, timeout, provenance-spoof and approval-bypass cases; their trace gates say what was blocked and why.
5. **2:35–3:00 — Close with evidence and limits.** State the 47-test backend pass and production UI build. Clarify there are no live Google credentials, live traffic calls, alert dispatches, or hosted deployment.

### Three evidence-backed differentiators

- **Inspectable agent coordination:** the hosted-mode browser smoke rendered all six specialist handoffs, their mock labels and the privacy disclosure; it passed at 1440 px and 390 px with zero page errors or non-local requests.
- **Provenance and action gates:** adversarial tests reject unknown evidence IDs, require police verification and pin confirmation before routing, and return 409 for public alert approval before verification or after failed review.
- **Honest degradation:** duplicate reports do not become corroboration; stale/unavailable route payloads are discarded; a specialist timeout prevents later agent and route calls. These are exercised with synthetic fixtures and mocked boundaries only.
- **Replay/race handling:** concurrent exact reports yield one incident; approvals/verification serialize; repeated approval and same-note resolution replay the original result; stale route versions are rejected. The tests use local SQLite plus a mocked Postgres advisory-lock call, not a live Neon database.

### Likely judge questions

**Is this connected to real traffic systems, and does it send alerts?** No. This checkout has no Maps/Routes, Firebase or Gemini credentials, has not called those live APIs, and has not been deployed. The four channel cards are simulations, and no alert publisher exists in the MVP.

**How does it avoid turning contradictory or fabricated inputs into instructions?** Public reports stay labelled unverified claims; exact full-report matches within 15 minutes are not counted twice; agents must cite IDs from the incident provenance register; the review and approval API fail closed. A traffic-police account must verify the incident and explicitly confirm the reported map pin before a route request can run. This is a bounded prototype, so human review remains essential.

### Concise limitations

No live service credentials, hosted deployment, independent traffic feed, or alert dispatch. Duplicate matching is exact normalized equality within 15 minutes, not fuzzy clustering. The evidence-ID gate validates source references, not the semantic truth of every model sentence. Routes are accepted only from a successful current API response; all demo/adversarial results here are local mocks.

## Release status

Public GitHub repository: [deepak-c04/roadguard-ai](https://github.com/deepak-c04/roadguard-ai), public, branch `main`.
No hosted service has been created or verified. Render was not accessible for sign-in, so no Render service was created. Cloudflare documentation confirms Python Workers can run FastAPI, serve bundled static assets, and query D1; the Free plan has 100,000 requests/day and 10 ms CPU per invocation, with D1 free-tier limits. However, this repository is not a drop-in Worker: it uses local SQLite as its primary store, Firebase Admin SDK for authentication/Firestore, and Google ADK for orchestration. Worker-local files are ephemeral, and Cloudflare's Python runtime only supports pure/PyEmscripten or Pyodide-provided packages. The existing ADK/Firebase Admin dependency set was not packaged or runtime-verified there. A D1 storage adapter and compatible auth/ADK integration (or a separately hosted backend) would be a migration; no compatible no-migration deployment was verified. The connected account already contains unrelated Workers/D1 resources; none were modified or reused. No billing was enabled. Official references: [FastAPI on Python Workers](https://developers.cloudflare.com/workers/languages/python/packages/fastapi/), [Python package support](https://developers.cloudflare.com/workers/languages/python/packages/), [Workers limits](https://developers.cloudflare.com/workers/platform/limits/), [D1 Free-plan limits](https://developers.cloudflare.com/d1/platform/pricing/), [Python Worker D1 bindings](https://developers.cloudflare.com/d1/examples/query-d1-from-python-workers/), and [Python Worker file persistence behavior](https://developers.cloudflare.com/workers/languages/python/stdlib/). Do not use a hosted demo for real incident operations.

## Vercel + Neon adapter branch

- Branch: `feat/vercel-neon-free-adapter`, based on the then-current public `main` commit `992d55d23c4165b418dab449b3fdb335caabc0f4`.
- Intended Vercel project settings: repository root `./`; Framework Preset `FastAPI`; Build Command `npm run build`; Output Directory unset; Fluid Compute enabled; Python function timeout 180 seconds. The unrelated existing `groupcarbuyingindia` Vercel project is out of scope and must remain untouched.
- Persistence: `DATABASE_URL` must contain a Neon pooled Postgres connection string. Startup runs the idempotent DDL in `backend/migrations/001_neon.sql`; Neon failures return 503 and do not fall back to ephemeral SQLite. The schema stores incident JSONB and shared global/caller quota windows.
- Quotas: synthetic demo is capped at 5 runs/day globally and per caller, plus 2 runs/minute globally and per caller (maximum 30 model requests/day across six agents). Public reports and maps are capped at 20 requests/day and 3/minute; verification is capped at 10/day and 3/minute. Hosted storage/quota failures fail closed.
- Hosted AI: Vercel supplies `VERCEL_OIDC_TOKEN`. Set `ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED=true` only after confirming `nvidia/nemotron-3.5-lightning-free` is still Free and disabling AI Gateway's “Fallback to Vercel Keys” setting. Requests pin that model and `providerOptions.gateway.only=["nvidia"]`; there is no other model/provider fallback. The Free NVIDIA endpoint logs prompts/outputs and is trial/demo-only, so hosted inference accepts only the built-in synthetic incident; `/api/reports` returns 403 and the UI warns and disables that intake. No hosted request was sent.
- Runtime size: local installed `site-packages` is approximately 492 MB with Google ADK and Google client dependencies, close to Vercel's standard 500 MB Python function limit. Root `requirements.txt` omits Google ADK for the Vercel runtime and keeps it in `backend/requirements.txt` for local Gemini behavior. The exact hosted artifact size is not verified.
- External credentials: no Neon database, Firebase service-account credentials, Maps key, Gemini key, or verified deployment credentials have been created in this work. Firebase and Maps are optional server-side integrations and remain unconfigured. No real route, police verification or alert dispatch was performed.
- Resource state: this branch contains only local adapter/config/docs/test changes. No Vercel project, Neon project/database, AI Gateway key, hosted deployment, paid add-on, or Cloudflare Worker/D1 resource was created or changed. Deployment is a later review/setup step.

Official deployment references: [Vercel FastAPI](https://vercel.com/docs/frameworks/backend/fastapi), [Vercel Python limits and Fluid Compute duration](https://vercel.com/docs/functions/limitations), [Vercel AI Gateway Python/OIDC](https://vercel.com/docs/ai-gateway/sdks-and-apis/python), [Gateway provider allowlisting](https://vercel.com/docs/ai-gateway/models-and-providers/provider-options), [NVIDIA model price and data handling](https://vercel.com/ai-gateway/models/nvidia/nemotron-3.5-lightning-free), and [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project).
