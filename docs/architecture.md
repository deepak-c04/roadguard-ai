# Agent architecture and safety gates

## Problem and solution

The system transforms incomplete public incident reports into reviewable, evidence-bounded handoffs. It preserves uncertainty, uses live route results only when they exist, and requires authorized human review before any future official alert path. The present MVP records approvals and shows four simulated channel previews; it has no external alert delivery implementation.

## Flow

```mermaid
flowchart TD
  U[Public report] --> V[Validate fields and coordinates]
  V --> DG{Exact normalized duplicate?}
  DG -- yes --> DX[Reuse record; do not add corroboration or rerun]
  DG -- no --> S[(SQLite durable record)]
  S --> O[Coordinator: max 6 specialist handoffs]
  O --> A[1 Accident Report Analyzer]
  A --> B[2 Verification Assistant]
  B --> C[3 Traffic Impact Analyzer]
  C --> G{Traffic-police decision}
  G -- pending --> N[No route call; verification required]
  G -- reject with reason --> RJ[Record rejection; clear routes and prior approval]
  G -- verify --> GP{Officer confirmed reported pin?}
  GP -- no --> N3[No route call; pin is unverified]
  GP -- yes --> X{Explicit destination supplied?}
  X -- yes --> R[Google Routes API tool]
  X -- no --> N2[No route call; no route inferred]
  R --> D[4 Alternative Route Planner]
  N --> D
  N2 --> D
  N3 --> D
  D --> E[5 Alert Coordinator: draft only]
  E --> RL[One-pass human safety review loop]
  RL --> H{Authorized human approval?}
  H -- no --> Q[Hold; no dispatch]
  H -- yes --> I[Four channel previews: simulated]
  I --> J[6 Incident Resolution Agent]
  J --> K{Authorized resolution evidence?}
  K -- no --> Q
  K -- yes --> S
  S -. optional mirror .-> F[(Firestore)]
  B -. token + claims .-> FA[Firebase Auth]
  O -. configured only .-> M[Gemini via Google ADK]
  A -. opt-in local demo only .-> OL[One qwen3.5:9b call at 127.0.0.1:11434]
```

## Specialist contracts

| Specialist | Input / handoff | Constraint |
|---|---|---|
| Accident Report Analyzer | Original report fields | Extracts only supplied facts; cannot infer injuries, cause, or closure. |
| Verification Assistant | Facts plus evidence and authority state | Unverified stays unverified; authorized verification uses Firebase Auth claims. |
| Traffic Impact Analyzer | Verified facts and live evidence | Unknown if no verified/live traffic data; no traffic feed is fabricated. |
| Alternative Route Planner | Actual Google Routes response | Requires traffic-police verification, explicit reported-pin confirmation, and a supplied destination; non-live/stale/error responses yield no route. |
| Alert Coordinator | Supported facts, verification, routes | Creates draft only. A human approval record does not send a message. |
| Incident Resolution Agent | Authorized resolution note and evidence | Does not resolve on its own; demo resolution is marked synthetic. |

Each specialist receives a structured Pydantic handoff containing the incident id, goal, registered evidence source IDs and trust labels, prior findings and review status, plus current incident context. The agent may cite only IDs in that provenance register; an unknown or missing citation blocks the agent and all downstream work. In live AI mode, the backend makes one Gemini-backed ADK agent invocation for each specialist, maximum 6 total, with a 24-second per-agent timeout and 6 KB context cap. Handoffs do not retry automatically; a timeout stops later model calls and tools. The UI shows the plan, input, output, observation, and state for each step and for the actual persistence and Routes tool operations. A single deterministic review pass requires successful handoffs, authorized verification, no unsupported route claims and no publication attempt. Rejected drafts stay on hold for a human.

When `ROADGUARD_LOCAL_OLLAMA_ENABLED=true` in a non-hosted process, the exact built-in synthetic demo fixture may invoke qwen3.5:9b once for Accident Report Analyzer at the fixed loopback URL. The five following specialist handoffs are deterministic and labeled simulated; no Ollama retry, alternate model, remote provider, Routes call, or alert dispatch follows. The local prompt and response are size-bounded and use a JSON schema whose evidence IDs are selected from the registered handoff. Invalid citations or a failed call stop the workflow before route or approval work. Public reports and hosted requests never enter the Ollama path.

The Routes tool call is gated by authorized Firebase traffic-police verification, that officer's explicit confirmation of the reported map pin, and a destination explicitly supplied with the report. Any missing condition prevents the API request and leaves route output empty. Responses are accepted only with `status=live`; stale/unavailable response payloads are discarded.

## Data and trust boundaries

- The browser contains no Google or Firebase service credential. The backend fetches Google Maps Static imagery and calls Google Routes API. The server exchanges operator credentials with Firebase Auth over HTTPS; the browser holds the returned short-lived ID token in page memory and sends it only as bearer authorization to protected API operations.
- SQLite is the default durable local store. Firestore is an optional server-side mirror; a mirror failure does not erase the SQLite record.
- `/api/auth/login` is rate-limited and requires Firebase Auth plus the server-side Web API key; the response excludes refresh tokens and the UI does not persist the ID token. `verify`, `reject`, and non-demo `resolve` require Firebase token verification with the exact `traffic_police` claim; rejection also requires a reason and clears route evidence and prior approval. Non-demo `approve-alerts` accepts `traffic_police` or `alert_approver`. In simulation-only mode a local human can advance a demo record; this cannot authorize an official action.
- The current app exposes no external alert dispatch endpoint or channel credentials. Even after approval, all four channels remain simulations and `published=false`.
- The fallback map artwork is a schematic and is labelled accordingly. A server-rendered Google Static Maps image is shown only after its request loads; the UI does not call it live before that response. Route cards show only accepted current Google Routes responses.
- Public submissions are untrusted; all text is length-limited and rendered as React text. Synthetic incident data only for demo and tests.
- Public-report evidence stays an unverified user claim until an authorized officer records verification. Exact normalized duplicate reports within 15 minutes reuse the original unresolved record and are not counted as independent evidence. Conflicting reports remain separate, unresolved claims.
- Public alert approval fails closed unless verification succeeded and the latest safety-review trace is ready. The demo-only local approval is explicitly simulated and can never publish.
- Report creation uses a fingerprint-scoped lock: a concurrent exact duplicate reuses one incident and saves a receipt without replacing later trace writes. SQLite serializes within the local process; Neon uses a transaction-scoped PostgreSQL advisory lock.
- Incident verification reserves a short processing marker before model/tool work. Duplicate verification during processing returns 409; a completed replay returns the stored result and does not call Routes again. Approval and resolution transitions use incident-scoped locks; approvals replay without a second write, same-note resolutions replay, and conflicting resolution replays return 409.
- Routes requests carry a monotonically increasing per-incident version and request ID. A response that reports a different version or ID is discarded. Current live Google Routes responses do not echo a version, so the adapter associates the synchronous response with its active request; overlapping verification is serialized and stale/unavailable statuses fail closed.
- Officer attestations include the canonical fingerprint of the exact title, location, description, coordinates and supplied destination. Route evidence and review traces carry that report revision plus route version; the report/evidence revision digest includes the officer attestation and route payload. If facts change, verification, routes, review and approval are invalidated and the report returns to `needs_verification`. If facts change while Routes is pending, the result is discarded before persistence.
- Approval replay is bound to the current report/evidence revision, verification timestamp, route version, and a digest of the latest safety review. A mismatched binding returns 409 and clears the old approval. The API exposes no report `PUT` or `PATCH` endpoint; direct stored-fact mutation is detected on protected reads/actions and requires fresh police verification.
