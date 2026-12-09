# RoadGuard AI — Team 2

**Theme:** Multi-Agent Collaboration
**Problem:** Accident reports contain incomplete evidence, but traffic response depends on verified facts, accurate route data, and timely coordination. Unchecked automation could broadcast a false alert or fabricate a diversion.
**Solution:** A local-first incident command console coordinates six specialist agents through typed evidence handoffs, a one-pass safety review, an authorized traffic-police verification gate, and human approval. It records tool inputs, outputs and observations and keeps external dispatch disabled.

## Deliverables

- [README and local run steps](README.md)
- [Agent architecture and safety flow](docs/architecture.md)
- [Repository provenance and reuse record](docs/repository-audit.md)
- [3:42 local synthetic AI demo video](outputs/roadguard-demo.mp4)
- [Historical 3:11 deterministic-only recording](outputs/roadguard-demo-historical.mp4)

## Validation

- Tested source commit: `c9d52f578b96715e3bf4d17fd77720146e7190d5` on `feat/vercel-neon-free-adapter`.
- `.venv/bin/python -m unittest discover -s backend/tests -p 'test_*.py'` — 65 tests passed (20 workflow + 20 serverless-adapter + 18 adversarial/race + 7 local Ollama adapter tests). New regressions confirm Firebase Admin is in the Vercel dependency set while Google ADK stays out, and Gemini is not reported as available in the hosted runtime even if its secret variable exists.
- `npm run build` — passed; TypeScript and Vite 8.4.1 produced the client bundle.
- `python3 -m compileall -q backend`, Node syntax checks for hosted/accessibility smoke scripts, `git diff --check`, and tracked-file credential-pattern scan — passed.
- `npm run smoke:ui-controls` — passed: help navigation works at desktop/mobile widths; public incidents with a failed/gated review are disabled; the synthetic-only approval remains available and `published=false`; zero browser errors and external requests.
- `npm run smoke:judge` with local Vite/FastAPI/SQLite servers and cloud credentials cleared — all 18 checks passed. The browser exercised report validation/intake, duplicate handling, six specialist traces, route gate, map fallback, disabled failed-review approval plus separate API authorization, simulation-only approval/resolution, and replay. It recorded zero external requests. The Agent team navigation check waits for smooth scrolling to finish before measuring visibility.
- `node scripts/hosted-mode-smoke.mjs` and `node scripts/accessibility-smoke.mjs` with `.venv/bin/python scripts/hosted-mode-smoke-server.py` — passed against local mocks. The status-board regression checked that partial configuration reads “HOSTED DEMO · PARTIAL SERVICES CONFIGURED · CALLS UNVERIFIED” and a cleared environment reads “HOSTED DEMO · SERVICES NOT CONFIGURED.” All nine feature cards with visible actions and schematic fallback explanation; hosted disclosure, disabled report input, API 403, six specialists, simulation-only approval and resolution were checked. Keyboard flow and focus return on Escape passed at 1440 px and 390 px, with zero browser errors, overflow or external requests. This is a focused accessibility check, not a WCAG conformance audit.
- Initial hosted synthetic workflow test at [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app): a built-in synthetic demo request returned 201, but the first pinned Gateway handoff failed with `RuntimeError`; all six steps were blocked, zero Routes calls occurred and no alert was published. No successful hosted inference is claimed.
- Latest production deployment: `dpl_42PfLZq24o7tozJ6dECVq3PoGmTj`, READY and aliased to [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app), deployed from feature commit `ac02f8eb1111ca58721be1969b6fb21a97ff8a94`. Read-only production GETs returned `/` 200, `/api/health` 200 with `ok=true`, `hosted=true`, Firebase/Auth configured, hosted Gemini unavailable, Maps unavailable, and `/api/incidents` 200 with five synthetic records. The live dashboard showed the corrected partial-configuration/calls-unverified banner, five-record queue, Firebase sign-in configured/unverified, all nine feature cards and the trace. No inference request or incident mutation was made during deployment or verification.
- Existing local recording: `.venv/bin/python scripts/demo-recording-server.py` plus `node scripts/record-demo-video.mjs` — synthetic report, duplicate replay, six-agent timeline, blocked route gate, simulation-only approval and resolution; zero page errors and zero non-local request origins. This 3:11 video predates the local Ollama adapter.
- Local Ollama offline diagnosis and successful one-shot: the first saved trace showed `RuntimeError`, and the daemon log had no matching request at the recorded time. The workflow's sanitized context omitted `report_fingerprint`, which `generate_local_ollama()` requires before opening an HTTP client. That first attempt never reached Ollama. Its old `inference_count: 1` was emitted before HTTP and was inaccurate; failure traces now record only `tool_attempted`. The fingerprint is passed only to backend preflight, while prompt content remains built from the fixed bundled fixture. A mocked end-to-end regression covers this path. After the fix, exactly one real request to `127.0.0.1:11434/api/chat` returned HTTP 200 from `qwen3.5:9b`; the trace reports `done=true`, one inference, 238 output characters and 10.06 seconds. The incident remains unverified, five follow-ups are simulated, Routes was not called, and no alert was published. Gemini, Gateway, Maps and Firebase were disabled for that run. No retry was made.
- Read-only replay recording: `node scripts/record-local-ai-replay.mjs` consumed the saved incident while the API server had local Ollama and all other providers disabled. It issued zero write requests, made zero model requests during capture, recorded zero external origins and zero browser errors. The displayed trace verifies one previous successful call, still-unverified status, five simulated follow-ups, and no Routes/alert action.
- Current video `outputs/roadguard-demo.mp4`: `ffprobe` reports H.264, 1440×960, 25 fps, 222.44 seconds (3:42), 5,274,339 bytes. `ffmpeg -v error -i outputs/roadguard-demo.mp4 -f null -` completed with no decode errors. Start (00:00:05), middle (00:01:51), and end (00:03:37) frames were extracted and visually inspected. The earlier 191.28-second (3:11), 4,125,438-byte file is preserved at `outputs/roadguard-demo-historical.mp4`; its SHA-256 matches the original.

Automated tests use deterministic fixtures and mock external AI/database boundaries. The production smoke used only the built-in synthetic case; its Gateway request failed and triggered fail-closed handling, so hosted AI remains unverified. The current video replays one actual local Ollama result for synthetic data, recorded from app source commit `822af3190a5bbd702ad934fbcf02498662daf044`. It clearly labels the five later agents as simulated and shows the unresolved human gate, zero routes and simulation-only channels. The capture itself made no model request. It does not demonstrate hosted Vercel behavior, live Google APIs, or real incident handling.


### Local judge-checklist improvements

These committed changes add a backend-only Firebase email/password sign-in surface with short-lived in-memory UI tokens and claim checks; a traffic-police-only reject endpoint with reason, revision-bound audit trace, route/approval invalidation and replay protection; visible Report Accident / Traffic Police / Traffic Map / Alert navigation; unfilled coordinate inputs to prevent an assumed map pin; live route cards only for accepted Google Routes results; accurate loaded-map versus schematic labels; incident-specific simulated alert copy with a browser speech preview; and safer rejected/resolved UI states.

Validation on the current source branch is recorded above. Firebase Auth and Firestore are configured in production, but no operator account/custom role claim was created, no sign-in was attempted, and no live Firestore read/write was performed. The health check verifies SDK initialization only. Maps/Routes have not been called. No alert channel was used. The local browser smoke command is `npm run smoke:judge` with the two servers and isolated database described in README.

The browser speech preview is not claimed as verified audio playback: the repeatable smoke replaces the browser speech sink. The built-in synthetic sample helper fills fixed demo coordinates only; this build has no map picker or geocoder. The work is committed and pushed on the feature branch; public `main` remains untouched.

## Live-service status

Production status: Firebase email/password Auth and a Firestore Standard database in Mumbai (`asia-south1`) are configured on Firebase Spark ($0/month). The database is currently empty. The dedicated service account `roadguard-vercel-firebase` is stored as a Vercel sensitive variable and has only Cloud Datastore User plus Firebase Authentication Viewer; no credential value is included in this repository. Production health confirms Firebase Admin/Auth configuration, but no live sign-in or Firestore read/write has been exercised. No officer account or `traffic_police`/`alert_approver` custom claim exists, so protected police actions remain unavailable and unverified. Google Maps/Routes remain unavailable because the Google Cloud project has no billing account; billing and free-trial activation were not enabled. Gemini is not available in the Vercel runtime; `GEMINI_API_KEY` is stored only as a Vercel sensitive variable, but the hosted adapter does not use it. The pinned synthetic-only NVIDIA Gateway attempt failed at its first handoff; no successful hosted inference is claimed. Public report intake remains disabled, no alert was published, and four alert channels remain simulations. Google Routes is gated behind authorized police verification, pin confirmation, and a user-supplied destination.

## Judge pack

### 30-second pitch

RoadGuard AI turns fragmented accident reports into a traceable, human-governed workflow. Six specialist agents assess only registered evidence, while explicit police verification and pin confirmation gate route requests, a safety review gates approval, and external alert dispatch remains disabled. The demo uses synthetic incidents and labels every simulated action.

### Three-minute demo path

1. **0:00–0:25 — State the problem and guardrails.** Open the local operator console. Point out the synthetic/demo status and the message that alert channels are previews only.
2. **0:25–1:15 — Run the synthetic case.** Select **Run demo flow**. Expand several timeline entries to show plan, input/output, observation and source ID. Scroll the six specialist handoffs; call out that the route gate blocks on absent police verification and no route was fabricated.
3. **1:15–1:55 — Show human controls.** Point to the sign-in configured/unverified police panel and the explicit reported-pin checkbox. Explain that there is no officer account, so protected controls stay unavailable. Show that channels are simulated and a demo approval records no dispatch.
4. **1:55–2:35 — Show the hostile cases.** Run `.venv/bin/python -m unittest backend.tests.test_adversarial_scenarios -v`. Summarize the conflicting-report, duplicate, stale-route, timeout, provenance-spoof and approval-bypass cases; their trace gates say what was blocked and why.
5. **2:35–3:00 — Close with evidence and limits.** State the 65-test backend pass and successful production UI/API deployment. Clarify that one local Qwen call completed on the bundled synthetic sample, while hosted AI failed at its first handoff; Maps/Routes and alert dispatch are not configured.

### Three evidence-backed differentiators

- **Inspectable agent coordination:** the hosted-mode browser smoke rendered all six specialist handoffs, their mock labels and the privacy disclosure; it passed at 1440 px and 390 px with zero page errors or non-local requests.
- **Provenance and action gates:** adversarial tests reject unknown evidence IDs, require police verification and pin confirmation before routing, and return 409 for public alert approval before verification or after failed review.
- **Honest degradation:** duplicate reports do not become corroboration; stale/unavailable route payloads are discarded; a specialist timeout prevents later agent and route calls. These are exercised with synthetic fixtures and mocked boundaries. The one local inference was limited to the bundled sample and left the incident unverified.
- **Replay/race handling:** concurrent exact reports yield one incident; approvals/verification serialize; repeated approval and same-note resolution replay the original result; stale route versions are rejected. The tests use local SQLite plus a mocked Postgres advisory-lock call, not a live Neon database.

### Likely judge questions

**Is this connected to real traffic systems, and does it send alerts?** No. One local Qwen call analyzed the bundled synthetic sample. Firebase Admin/Auth are configured but no officer account or real data operation was verified; Maps/Routes are unavailable; hosted Gateway inference failed at its first handoff. Four channel cards are simulations, and no alert publisher exists in the MVP.

**How does it avoid turning contradictory or fabricated inputs into instructions?** Public reports stay labelled unverified claims; exact full-report matches within 15 minutes are not counted twice; agents must cite IDs from the incident provenance register; the review and approval API fail closed. A traffic-police account must verify the incident and explicitly confirm the reported map pin before a route request can run. This is a bounded prototype, so human review remains essential.

### Concise limitations

No live Maps/Routes, independent traffic feed, or alert dispatch. Firebase Admin/Auth are configured, but no officer identity/claims or live Firestore operation has been verified. Hosted AI inference is not working yet: the one synthetic request failed at its first Gateway handoff. Exactly one local Ollama inference succeeded on the bundled synthetic sample; this does not verify semantic truth or authorize action, and human verification is still required. Duplicate matching is exact normalized equality within 15 minutes, not fuzzy clustering. The evidence-ID gate validates source references, not the semantic truth of every model sentence. Routes are accepted only from a successful current API response; other demo/adversarial scenarios use mocks.

## Release status

Public repository: [deepak-c04/roadguard-ai](https://github.com/deepak-c04/roadguard-ai/tree/feat/vercel-neon-free-adapter). Work is isolated to `feat/vercel-neon-free-adapter`; public `main` was not changed. Backend test source commit: `c9d52f578b96715e3bf4d17fd77720146e7190d5`. Corrected UI source commit built, browser-tested, and deployed: `ac02f8eb1111ca58721be1969b6fb21a97ff8a94`.

Production UI/API: [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app), Vercel Hobby. Latest verified deployment `dpl_42PfLZq24o7tozJ6dECVq3PoGmTj` is READY and public at the production alias. On 2026-12-09, anonymous GET `/`, `/api/health`, and `/api/incidents` returned HTTP 200; health reported `ok=true`, `hosted=true`, Firebase/Auth configured, hosted Gemini unavailable, and Maps unavailable. The incident list returned five synthetic records. The browser dashboard visibly rendered “HOSTED DEMO · PARTIAL SERVICES CONFIGURED · CALLS UNVERIFIED,” the feature status cards and trace. No hosted AI/model request or incident mutation occurred during this verification.

Production persistence uses a temporary Neon Claimable Postgres database with `DATABASE_URL` held only in Vercel-sensitive and ignored local environment configuration. The temporary, unclaimed project expires at `2026-12-11 14:16:46 UTC`; it is not durable production storage. No payment or paid plan was enabled.

Hosted AI remains unavailable. The current Vercel catalog lists the NVIDIA model as Free, but its provider logs prompts and outputs and classifies it as trial-only. The Hobby AI Gateway Settings page exposes no team settings; BYOK has no configured provider keys. One synthetic-only demo request returned 201, but its first AI handoff failed with `RuntimeError`; downstream agents stopped, no Routes call occurred, and no alert was published. No successful hosted inference is claimed. Firebase Admin/Auth initialize, but no login or Firestore operation was exercised and no officer account/custom claim exists. Gemini is not used by the hosted runtime. Maps/Routes are not configured because billing and the free trial were not enabled. The four alert-channel cards remain simulations.

Official deployment references: [Vercel OIDC runtime header](https://vercel.com/docs/oidc), [Vercel AI Gateway fallback settings](https://vercel.com/docs/ai-gateway/authentication-and-byok/byok#turn-off-fallback-to-vercel-keys), [NVIDIA model price and data handling](https://vercel.com/ai-gateway/models/nvidia/nemotron-3.5-lightning-free), and [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project). Do not use this hosted prototype for real incident operations.
