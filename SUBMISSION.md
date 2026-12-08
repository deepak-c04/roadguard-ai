# RoadGuard AI — Team 2

**Theme:** Multi-Agent Collaboration
**Problem:** Accident reports contain incomplete evidence, but traffic response depends on verified facts, accurate route data, and timely coordination. Unchecked automation could broadcast a false alert or fabricate a diversion.
**Solution:** A local-first incident command console coordinates six specialist agents through typed evidence handoffs, a one-pass safety review, an authorized traffic-police verification gate, and human approval. It records tool inputs, outputs and observations and keeps external dispatch disabled.

## Deliverables

- [README and local run steps](README.md)
- [Agent architecture and safety flow](docs/architecture.md)
- [Repository provenance and reuse record](docs/repository-audit.md)
- [3:29 desktop demo video](outputs/roadguard-demo.mp4)

## Validation

- `npm run build` — passed after the Vercel adapter and hosted-only safety disclosure changes; Vite 8.4.1 produced the client bundle.
- `.venv/bin/python -m unittest discover -s backend/tests -v` — 26 tests passed (11 existing workflow tests + 15 focused serverless-adapter tests).
- `.venv/bin/python -m compileall -q backend app.py`, `python3 -m json.tool vercel.json`, and `git diff --check` — passed.
- `node work/smoke.mjs` — desktop and 390 px browser flow passed; report intake, demo trace, review, approval, resolution; zero browser errors.
- `node scripts/hosted-mode-smoke.mjs` with `.venv/bin/python scripts/hosted-mode-smoke-server.py` running — local `VERCEL=1` browser emulation passed. Hosted prompt/output disclosure visible; report control disabled; synthetic public report POST returned 403; six mocked handoffs rendered; 1440 px and 390 px layouts had no horizontal overflow; sixth handoff reachable at 390 px; zero page errors or non-local request origins. AI/database adapters were local mocks; no live service call.
- `ffprobe outputs/roadguard-demo.mp4` — H.264, 1440×960, 208.88 seconds; full-file decode passed.

The tests use deterministic simulation only in demo/test paths; adapter tests mock the external AI/DB boundaries and send no requests. The existing video is an automated recording of the local app from before this deployment-adapter branch; it contains synthetic data and does not show a hosted Vercel request.

## Live-service status

Gemini, Google Maps/Routes, Firebase Auth and Firestore have real server-side integration code, but this checkout had no credentials configured. Their live calls have not been verified. No alert was published. Four alert channels remain simulations. Google Routes is not called before authorized traffic-police verification and a user-supplied destination.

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
