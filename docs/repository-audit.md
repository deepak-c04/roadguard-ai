# Assigned repository audit

Audited on 2026-12-08 via GitHub repository API, raw source/docs, and `git ls-remote --symref`. No source code was copied. The one shallow-clone attempt disconnected while fetching; API and raw file inspection succeeded.

| Repository | Default branch / current commit | License evidence | Relevant API or pattern |
|---|---|---|---|
| [google/adk-python](https://github.com/google/adk-python) | `main` / `9b211076961a07f8a34a5e97a24cbf921860b864` | GitHub API `Apache-2.0`; [LICENSE](https://github.com/google/adk-python/blob/main/LICENSE) | README shows `google.adk.Agent`, Gemini model configuration and `adk web`; source contains `LlmAgent`, `ToolContext`. |
| [google/adk-docs](https://github.com/google/adk-docs) | `main` / `4beb68c9f5846876ee419be67582f258a3fd9a8e` | GitHub API `Apache-2.0`; [LICENSE](https://github.com/google/adk-docs/blob/main/LICENSE) | Custom tool guide documents injected `ToolContext`; docs include multi-agent and agent quickstarts. |
| [visgl/react-google-maps](https://github.com/visgl/react-google-maps) | `main` / `71a5e4bcc276fae5228d7860ac315bfbfca4035d` | GitHub API `MIT`; [LICENSE.md](https://github.com/visgl/react-google-maps/blob/main/LICENSE.md) | React map components, hooks, and routes examples; use library APIs for a real map when a browser Maps key is configured. |
| [googlemaps-samples/js-api-samples](https://github.com/googlemaps-samples/js-api-samples) | `main` / `abe8e76f6968b5234aed95029e29c17896e3b319` | GitHub API `Apache-2.0`; [LICENSE](https://github.com/googlemaps-samples/js-api-samples/blob/main/LICENSE) | Routes samples build `google.maps.routes.ComputeRoutesRequest` and expose alternative-route examples. |
| [firebase/firebase-admin-python](https://github.com/firebase/firebase-admin-python) | `main` / `8fe9cb96fd65474fcb6a1329aadea5c321804234` | GitHub API `Apache-2.0`; [LICENSE](https://github.com/firebase/firebase-admin-python/blob/main/LICENSE) | `auth.verify_id_token` for Firebase Auth; `firestore.client` for server-side Firestore. |

## Reuse decision

Only public API names and design patterns above inform the implementation. RoadGuard orchestration, agent prompts/outputs, backend routes, UI, styling, diagrams and demo are original. No code is copied, so no third-party attribution block is required beyond this source register. We will not use or import another NIAT team's implementation.

## Live service status

At audit time, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_MAPS_API_KEY`, Firebase service-account JSON and `FIREBASE_PROJECT_ID` were all absent from the environment. The MVP must therefore display service availability as not configured and make no claims of live AI, Maps, Firebase, or external alert delivery.
