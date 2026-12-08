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

- Tested source commit: `822af3190a5bbd702ad934fbcf02498662daf044` on `feat/vercel-neon-free-adapter`.
- `.venv/bin/python -m unittest discover -s backend/tests -v` — 63 tests passed (20 workflow + 18 serverless-adapter + 18 adversarial/race + 7 local Ollama adapter tests). The added end-to-end local adapter regression uses mocked HTTP and verifies that the exact report fingerprint reaches backend preflight but is not included in the model prompt.
- `npm run build` — passed; TypeScript and Vite 8.4.1 produced the client bundle.
- `.venv/bin/python -m compileall -q backend app.py scripts/hosted-mode-smoke-server.py`, JSON validation, Node syntax checks for hosted/accessibility smoke scripts, `git diff --check`, and credential-pattern/ignored-env checks — passed.
- `npm run smoke:judge` with local Vite/FastAPI/SQLite servers and cloud credentials cleared — all 18 checks passed. The browser exercised report validation/intake, duplicate handling, six specialist traces, route gate, map fallback, unauthorized police/approval controls, simulation-only approval/resolution, and replay. It recorded zero external requests. The Agent team navigation check waits for smooth scrolling to finish before measuring visibility.
- `node scripts/hosted-mode-smoke.mjs` and `node scripts/accessibility-smoke.mjs` with `.venv/bin/python scripts/hosted-mode-smoke-server.py` — passed against local mocks. The status board rendered all nine feature cards with visible actions and schematic fallback explanation; hosted disclosure, disabled report input, API 403, six specialists, simulation-only approval and resolution were checked. Keyboard flow and focus return on Escape passed at 1440 px and 390 px, with zero browser errors, overflow or external requests. This is a focused accessibility check, not a WCAG conformance audit.
- Initial hosted synthetic workflow test at [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app): a built-in synthetic demo request returned 201, but the first pinned Gateway handoff failed with `RuntimeError`; all six steps were blocked, zero Routes calls occurred and no alert was published. No successful hosted inference is claimed.
- Latest production deployment after the adapter fix: `dpl_9ZmSfSid5khbuWgkttdFTmsKPm3L`, created from a clean checkout of source commit `822af3190a5bbd702ad934fbcf02498662daf044`. Vercel inspection reported READY/production and omitted Git source metadata. Anonymous read-only GET `/` returned 200 and `/api/health` returned `ok=true`; no inference request was made.
- Existing local recording: `.venv/bin/python scripts/demo-recording-server.py` plus `node scripts/record-demo-video.mjs` — synthetic report, duplicate replay, six-agent timeline, blocked route gate, simulation-only approval and resolution; zero page errors and zero non-local request origins. This 3:11 video predates the local Ollama adapter.
- Local Ollama offline diagnosis: the saved synthetic trace showed a `RuntimeError` and the daemon log had no matching request at the recorded time. Code inspection found that the workflow's sanitized in-memory incident context omitted `report_fingerprint`, which `generate_local_ollama()` requires before it constructs an HTTP client. The real Ollama endpoint was therefore not called. The old error trace's `inference_count: 1` was emitted by the exception handler before HTTP and was inaccurate; the fix removes that count on failures and records only `tool_attempted`. The report digest is passed only to backend preflight; the prompt is built from the fixed bundled fixture. A deterministic regression verifies the path using mocked HTTP. No successful real local inference is claimed. The attempted replacement video was not finalized; the existing MP4 remains historical.
- After that blocked attempt, the 390 px local operator browser showed all nine feature cards, all six specialist traces, and `Local Ollama stopped · no fallback`; document width equaled viewport width, with zero page errors or external requests.
- `ffprobe` — H.264, 1440×960, 25 fps, 191.28 seconds (3:11), 4,125,438 bytes; `ffmpeg -v error -i outputs/roadguard-demo.mp4 -f null -` — full-file decode passed. Start (00:00:02), middle (00:01:48) and end frames were extracted and visually inspected.

Local tests use deterministic synthetic fixtures and mock external AI/database boundaries. The production smoke used only the built-in synthetic case; its Gateway request failed and triggered fail-closed handling, so it does not demonstrate successful hosted AI. The video was captured from source commit `a8b845e97a6a2ad9941ab28f7d0741b56beb5cb2`, before the backend-only revision-binding audit and local Ollama adapter. It contains synthetic data and does not demonstrate hosted Vercel behavior or later revision invalidation behavior. The local preflight defect is fixed and mock-tested, but the successful real Ollama inference path remains unverified.


### Local judge-checklist improvements

These committed changes add a backend-only Firebase email/password sign-in surface with short-lived in-memory UI tokens and claim checks; a traffic-police-only reject endpoint with reason, revision-bound audit trace, route/approval invalidation and replay protection; visible Report Accident / Traffic Police / Traffic Map / Alert navigation; unfilled coordinate inputs to prevent an assumed map pin; live route cards only for accepted Google Routes results; accurate loaded-map versus schematic labels; incident-specific simulated alert copy with a browser speech preview; and safer rejected/resolved UI states.

Validation on the current source branch is recorded above. Firebase sign-in and rejection paths use mocked Firebase calls/role claims; no Firebase account was configured or used. Maps/Routes have not been called. No alert channel was used. The local browser smoke command is `npm run smoke:judge` with the two servers and isolated database described in README.

The browser speech preview is not claimed as verified audio playback: the repeatable smoke replaces the browser speech sink. The built-in synthetic sample helper fills fixed demo coordinates only; this build has no map picker or geocoder. The work is committed and pushed on the feature branch; public `main` remains untouched.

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
5. **2:35–3:00 — Close with evidence and limits.** State the 63-test backend pass and successful production UI/API deployment. Clarify that hosted AI failed at its first handoff and the local Ollama attempt exposed a preflight defect fixed under mocked regression; Google credentials and alert dispatch are not configured.

### Three evidence-backed differentiators

- **Inspectable agent coordination:** the hosted-mode browser smoke rendered all six specialist handoffs, their mock labels and the privacy disclosure; it passed at 1440 px and 390 px with zero page errors or non-local requests.
- **Provenance and action gates:** adversarial tests reject unknown evidence IDs, require police verification and pin confirmation before routing, and return 409 for public alert approval before verification or after failed review.
- **Honest degradation:** duplicate reports do not become corroboration; stale/unavailable route payloads are discarded; a specialist timeout prevents later agent and route calls. These are exercised with synthetic fixtures and mocked boundaries only.
- **Replay/race handling:** concurrent exact reports yield one incident; approvals/verification serialize; repeated approval and same-note resolution replay the original result; stale route versions are rejected. The tests use local SQLite plus a mocked Postgres advisory-lock call, not a live Neon database.

### Likely judge questions

**Is this connected to real traffic systems, and does it send alerts?** No. The Vercel UI/API is deployed, but Maps/Routes, Firebase, and Gemini are not configured. The single synthetic Gateway demo failed closed at its first handoff. Four channel cards are simulations, and no alert publisher exists in the MVP.

**How does it avoid turning contradictory or fabricated inputs into instructions?** Public reports stay labelled unverified claims; exact full-report matches within 15 minutes are not counted twice; agents must cite IDs from the incident provenance register; the review and approval API fail closed. A traffic-police account must verify the incident and explicitly confirm the reported map pin before a route request can run. This is a bounded prototype, so human review remains essential.

### Concise limitations

No live Maps/Routes or Firebase credentials, independent traffic feed, or alert dispatch. Hosted AI inference is not working yet: the one synthetic request failed at its first Gateway handoff. The local Ollama adapter's missing-fingerprint preflight defect is fixed and mock-tested, but no actual local inference has been verified. Duplicate matching is exact normalized equality within 15 minutes, not fuzzy clustering. The evidence-ID gate validates source references, not the semantic truth of every model sentence. Routes are accepted only from a successful current API response; local demo/adversarial results use mocks.

## Release status

Public repository: [deepak-c04/roadguard-ai](https://github.com/deepak-c04/roadguard-ai). Work is isolated to `feat/vercel-neon-free-adapter`; public `main` was not changed. Source commit tested and deployed: `c8a96b798fcda5c3412874294731485f48ad7014`.

Production UI/API: [roadguard-ai-niat.vercel.app](https://roadguard-ai-niat.vercel.app), Vercel Hobby. Latest deployment `dpl_9ZmSfSid5khbuWgkttdFTmsKPm3L` is READY; its generated deployment URL is protected by Vercel authentication, while the production alias is public. Anonymous GET `/` returned 200 and GET `/api/health` returned `ok=true`. The source was deployed from clean checkout commit `822af3190a5bbd702ad934fbcf02498662daf044`; Vercel CLI metadata did not expose a Git SHA. No hosted AI/model request occurred during deployment or verification.

Production persistence uses a temporary Neon Claimable Postgres database with `DATABASE_URL` held only in Vercel-sensitive and ignored local environment configuration. The temporary, unclaimed project expires at `2026-12-11 14:16:46 UTC`; it is not durable production storage. No payment or paid plan was enabled.

Hosted AI remains unavailable. The current Vercel catalog lists the NVIDIA model as Free, but its provider logs prompts and outputs and classifies it as trial-only. The Hobby AI Gateway Settings page exposes no team settings; BYOK has no configured provider keys. One synthetic-only demo request returned 201, but its first AI handoff failed with `RuntimeError`; downstream agents stopped, no Routes call occurred, and no alert was published. No successful hosted inference is claimed. Firebase Auth/Firestore, Gemini and Maps/Routes are not configured or verified; the officer gate stays disabled without Firebase. The four alert-channel cards remain simulations.

Official deployment references: [Vercel OIDC runtime header](https://vercel.com/docs/oidc), [Vercel AI Gateway fallback settings](https://vercel.com/docs/ai-gateway/authentication-and-byok/byok#turn-off-fallback-to-vercel-keys), [NVIDIA model price and data handling](https://vercel.com/ai-gateway/models/nvidia/nemotron-3.5-lightning-free), and [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project). Do not use this hosted prototype for real incident operations.
