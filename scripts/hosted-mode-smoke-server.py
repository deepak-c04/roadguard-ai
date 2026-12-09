"""Local-only hosted-mode browser smoke with mocked AI and persistence."""
import os
import sys
from contextlib import nullcontext
from pathlib import Path

for name in (
    "DATABASE_URL", "VERCEL_OIDC_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY",
    "GOOGLE_MAPS_API_KEY", "GOOGLE_ROUTES_API_KEY", "FIREBASE_PROJECT_ID", "FIREBASE_SERVICE_ACCOUNT_JSON",
    "GOOGLE_APPLICATION_CREDENTIALS", "ROADGUARD_LOCAL_OLLAMA_ENABLED",
):
    os.environ.pop(name, None)
os.environ["VERCEL"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import agents, integrations, store
from backend.main import app
import uvicorn

records = {}
store.initialize = lambda: None
store.save = lambda incident: records.__setitem__(incident["id"], dict(incident))
store.get = lambda incident_id: records.get(incident_id)
# Match the production store's newest-first list so repeated local smoke runs
# keep their fresh synthetic incidents visible ahead of older fixture state.
store.all_incidents = lambda: list(reversed(records.values()))
store.consume_quota = lambda *args, **kwargs: True
# The browser harness is in-memory, so model the server-side transaction locks locally too.
store.report_fingerprint_lock = lambda fingerprint: nullcontext()
store.incident_action_lock = lambda incident_id: nullcontext()
integrations.init_firebase = lambda: None
integrations.ai_gateway_ready = lambda *, oidc_token=None: True
original_service_status = integrations.service_status

def mock_service_status(*, oidc_token=None):
    status = original_service_status(oidc_token=oidc_token)
    status["vercel_ai_gateway"] = False
    status["status"]["vercel_ai_gateway"] = "local_mock_only_not_connected"
    return status

integrations.service_status = mock_service_status

async def mock_gateway_specialist(name, instruction, context, *, oidc_token=None):
    return {
        "summary": f"Synthetic sample reviewed by mocked {name} adapter.",
        "confidence": 0.8,
        "evidence": context.get("handoff", {}).get("evidence", [])[:1],
        "needs_review": True,
        "published": False,
    }

agents._gateway_specialist = mock_gateway_specialist
original_step = agents._step

def mark_mock_step(agent, kind, input_text, output, observation, state="done"):
    if kind == "specialist handoff" and state == "done":
        observation = "Local deterministic AI adapter mock; synthetic fixture only. No outbound AI request."
        state = "simulated"
    if kind.startswith("tool call · persist"):
        output = {"tool": "in_memory.mock_persistence", "record_id": output.get("record_id"), "result": "simulated"}
        observation = "Local in-memory persistence mock; no SQLite or Neon write."
        state = "simulated"
    return original_step(agent, kind, input_text, output, observation, state)

agents._step = mark_mock_step

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18732, log_level="warning")
