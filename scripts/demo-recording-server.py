"""Credential-free local server for the reproducible RoadGuard demo recording."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
recording_dir = ROOT / "work" / "demo-recording"
recording_dir.mkdir(parents=True, exist_ok=True)
database_path = recording_dir / "roadguard.sqlite"
database_path.unlink(missing_ok=True)
record_local_ollama = os.getenv("ROADGUARD_RECORD_LOCAL_OLLAMA", "").lower() == "true"
for name in (
    "VERCEL", "DATABASE_URL", "VERCEL_OIDC_TOKEN", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_MAPS_API_KEY", "FIREBASE_PROJECT_ID",
    "ROADGUARD_LOCAL_OLLAMA_ENABLED", "ROADGUARD_RECORD_LOCAL_OLLAMA",
    "FIREBASE_SERVICE_ACCOUNT_JSON", "GOOGLE_APPLICATION_CREDENTIALS",
):
    os.environ.pop(name, None)
if record_local_ollama:
    os.environ["ROADGUARD_LOCAL_OLLAMA_ENABLED"] = "true"
os.environ["ROADGUARD_DB_PATH"] = str(database_path)
sys.path.insert(0, str(ROOT))

import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False

from backend import integrations, store
integrations.GEMINI_KEY = None
integrations.MAPS_KEY = None
integrations._firebase_app = None
integrations._firestore = None
store.DB_PATH = os.environ["ROADGUARD_DB_PATH"]

import uvicorn
from backend.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18736, log_level="warning")
