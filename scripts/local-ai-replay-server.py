"""Serve the previously saved Ollama result with every provider disabled."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "work" / "ollama-one-shot.sqlite3"
if not DB_PATH.is_file():
    raise SystemExit("Saved synthetic Ollama run is missing: create it with the authorized one-shot local workflow first.")

for name in (
    "VERCEL", "DATABASE_URL", "VERCEL_OIDC_TOKEN", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_MAPS_API_KEY", "FIREBASE_PROJECT_ID",
    "FIREBASE_WEB_API_KEY", "FIREBASE_SERVICE_ACCOUNT_JSON", "GOOGLE_APPLICATION_CREDENTIALS",
):
    os.environ.pop(name, None)
os.environ["ROADGUARD_LOCAL_OLLAMA_ENABLED"] = "false"
os.environ["ROADGUARD_DB_PATH"] = str(DB_PATH)
sys.path.insert(0, str(ROOT))

import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False

from backend import integrations, store

integrations.GEMINI_KEY = None
integrations.MAPS_KEY = None
integrations._firebase_app = None
integrations._firestore = None
store.DB_PATH = str(DB_PATH)

import uvicorn
from backend.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18738, log_level="warning")
