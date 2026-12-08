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

- `npm run build` — passed.
- `.venv/bin/python -m unittest discover -s backend/tests -v` — 11 tests passed.
- `node work/smoke.mjs` — desktop and 390 px browser flow passed; report intake, demo trace, review, approval, resolution; zero browser errors.
- `ffprobe outputs/roadguard-demo.mp4` — H.264, 1440×960, 208.88 seconds; full-file decode passed.

The tests use deterministic simulation only in demo/test paths. The video is an automated recording of the running local app and contains synthetic data.

## Live-service status

Gemini, Google Maps/Routes, Firebase Auth and Firestore have real server-side integration code, but this checkout had no credentials configured. Their live calls have not been verified. No alert was published. Four alert channels remain simulations. Google Routes is not called before authorized traffic-police verification and a user-supplied destination.

## Release status

Public GitHub repository: [deepak-c04/roadguard-ai](https://github.com/deepak-c04/roadguard-ai), public, branch `main`.
No-cost deployment: a Render Free Blueprint is included at `render.yaml`. No hosted service has been created or verified; deployment is pending a Render account/session and coordinator duplicate-service check. Render Free web services sleep after inactivity and have ephemeral filesystems, so hosted SQLite is not durable. Do not use a hosted demo for real incident operations.
