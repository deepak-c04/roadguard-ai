import logging
import os
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import agents, integrations, store
from .models import Incident, PublicReport

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="RoadGuard AI", version="0.1.0", description="Human-approved incident coordination API")
APP_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = APP_ROOT / "dist"
cors_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
cors_origins.extend(origin.strip() for origin in os.getenv("ROADGUARD_CORS_ORIGINS", "").split(",") if origin.strip())
app.add_middleware(CORSMiddleware, allow_origins=cors_origins, allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@app.exception_handler(store.StoreUnavailable)
async def storage_unavailable(_request: Request, exc: store.StoreUnavailable):
    return Response(content='{"detail":"Persistence is temporarily unavailable"}', status_code=503, media_type="application/json")


@app.on_event("startup")
def startup() -> None:
    store.initialize()
    integrations.init_firebase()


def _model_record(record: dict[str, Any]) -> dict[str, Any]:
    return record


def _get_incident(incident_id: str) -> dict[str, Any]:
    incident = store.get(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


def _consume_quota(request: Request, lane: str, *, limit: int, window_seconds: int, burst_limit: int = 3, burst_window_seconds: int = 60) -> None:
    caller = request.client.host if request.client else "unknown"
    retry_after = window_seconds - int(time.time()) % window_seconds
    if not store.consume_quota(lane, caller, limit=limit, window_seconds=window_seconds):
        raise HTTPException(status_code=429, detail="Request quota reached; retry after the current window", headers={"Retry-After": str(retry_after)})
    retry_after = burst_window_seconds - int(time.time()) % burst_window_seconds
    if not store.consume_quota(f"{lane}:burst", caller, limit=burst_limit, window_seconds=burst_window_seconds):
        raise HTTPException(status_code=429, detail="Request burst limit reached; retry after the current window", headers={"Retry-After": str(retry_after)})


def _authority(authorization: str | None, required_roles: tuple[str, ...] = ("traffic_police",)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="A Firebase Auth ID token is required")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Firebase Auth ID token is empty")
    try:
        claims = integrations.verify_firebase_token(token)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Firebase token rejected: {type(exc).__name__}") from exc
    roles = claims.get("roles", [])
    if isinstance(claims.get("role"), str): roles = [*roles, claims["role"]]
    explicit = {role for role in ("traffic_police", "alert_approver") if claims.get(role) is True}
    if not set(required_roles).intersection(set(roles) | explicit):
        raise HTTPException(status_code=403, detail="This operation requires an authorized traffic-police or alert-approver account")
    return claims


@app.get("/api/health")
def health() -> dict[str, Any]:
    states = integrations.service_status()
    configured = all(states[k] for k in ("gemini", "maps", "firebase"))
    hosted = bool(os.getenv("VERCEL"))
    return {"ok": True, "mode": "live_credentials_configured" if configured else "demo", "hosted": hosted,
            "hosted_ai_policy": "built_in_synthetic_demo_only" if hosted else "local_configured_services",
            "services": states, "security": {"credentials_server_side_only": True, "external_alert_dispatch": False}}


@app.get("/api/incidents")
def list_incidents() -> dict[str, Any]:
    return {"incidents": store.all_incidents()}


@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str) -> dict[str, Any]:
    return {"incident": _get_incident(incident_id)}


@app.get("/api/map/static")
async def static_map(request: Request, lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180), route: str | None = None) -> Response:
    _consume_quota(request, "maps", limit=20, window_seconds=86400, burst_limit=3)
    if route is not None and len(route) > 6000:
        raise HTTPException(status_code=422, detail="Encoded route is too long")
    try:
        image, content_type = await integrations.fetch_static_map(lat, lng, route)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logging.warning("Google Static Maps request failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Google Static Maps request failed") from exc
    return Response(content=image, media_type=content_type, headers={"Cache-Control": "private, max-age=300", "X-RoadGuard-Map-Source": "Google Maps Static API"})


async def _create_report(payload: PublicReport, *, simulation: bool = False) -> dict[str, Any]:
    incident = Incident(id="RG-" + uuid4().hex[:7].upper(), title=payload.title.strip(), location=payload.location.strip(),
                        description=payload.description.strip(), severity="High" if simulation else "Unverified",
                        status="reported", created_at=datetime.now(timezone.utc).isoformat(), lat=payload.lat, lng=payload.lng,
                        verification="unverified", source="synthetic_demo" if simulation else "public_report",
                        destination_lat=payload.destination_lat, destination_lng=payload.destination_lng).model_dump()
    store.save(incident)
    incident = await agents.run_workflow(incident, simulation=simulation)
    store.save(incident)
    try: firestore_state = integrations.persist_firestore(incident)
    except Exception as exc: firestore_state = f"write_failed:{type(exc).__name__}"
    incident["persistence"] = {"sqlite": "written", "firestore": firestore_state}
    return incident


@app.post("/api/reports", status_code=201)
async def submit_report(payload: PublicReport, request: Request) -> dict[str, Any]:
    if os.getenv("VERCEL"):
        raise HTTPException(status_code=403, detail="Hosted report intake is disabled. Use only the built-in synthetic demo; do not submit real incidents.")
    _consume_quota(request, "reports", limit=20, window_seconds=86400, burst_limit=3)
    incident = await _create_report(payload)
    return {"incident": incident}


@app.post("/api/demo/run", status_code=201)
async def run_demo(request: Request) -> dict[str, Any]:
    _consume_quota(request, "demo", limit=5, window_seconds=86400, burst_limit=2)
    payload = PublicReport(**integrations.SYNTHETIC_DEMO_REPORT)
    incident = await _create_report(payload, simulation=True)
    return {"incident": incident, "notice": "Synthetic simulation. No official alert was published."}


@app.post("/api/incidents/{incident_id}/verify")
async def verify_incident(incident_id: str, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _consume_quota(request, "verification", limit=10, window_seconds=86400, burst_limit=3)
    claims = _authority(authorization, ("traffic_police",))
    incident = _get_incident(incident_id)
    incident["verification"] = "verified"
    incident["verified_by"] = str(claims.get("uid", "authorized_operator"))
    incident["verified_at"] = datetime.now(timezone.utc).isoformat()
    if incident["status"] == "needs_verification": incident["status"] = "awaiting_review"
    incident = await agents.run_workflow(incident)
    incident["verification"] = "verified"
    incident["verified_by"] = str(claims.get("uid", "authorized_operator"))
    incident["verified_at"] = datetime.now(timezone.utc).isoformat()
    store.save(incident)
    return {"incident": incident, "verified": True}


@app.post("/api/incidents/{incident_id}/approve-alerts")
def approve_alerts(incident_id: str, payload: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
    incident = _get_incident(incident_id)
    if payload.get("approved") is not True:
        raise HTTPException(status_code=400, detail="Set approved=true to record the review decision")
    if incident.get("source") != "synthetic_demo" or integrations.service_status()["firebase"]:
        claims = _authority(authorization, ("traffic_police", "alert_approver"))
        incident["approved_by"] = str(claims.get("uid", "authorized_operator"))
    else:
        incident["approved_by"] = "local_human_demo_review"
    incident["alert_state"] = "approved_simulated"
    incident["alert_approved_at"] = datetime.now(timezone.utc).isoformat()
    incident["external_dispatch"] = "not_configured"
    store.save(incident)
    return {"incident": incident, "published": False, "channels": "simulation_only"}


@app.post("/api/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: str, payload: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
    incident = _get_incident(incident_id)
    note = str(payload.get("resolution_note", "")).strip()
    if len(note) < 8 or len(note) > 500:
        raise HTTPException(status_code=400, detail="A resolution note of 8–500 characters is required")
    if incident.get("source") != "synthetic_demo" or integrations.service_status()["firebase"]:
        claims = _authority(authorization, ("traffic_police",))
        incident["resolved_by"] = str(claims.get("uid", "authorized_operator"))
    else:
        incident["resolved_by"] = "local_human_demo_review"
    incident["resolution_note"] = note
    incident["resolved_at"] = datetime.now(timezone.utc).isoformat()
    incident["status"] = "resolved"
    store.save(incident)
    try: integrations.persist_firestore(incident)
    except Exception: logging.exception("Firestore resolution mirror failed")
    return {"incident": incident, "resolved": True}


if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


@app.get("/")
def root():
    index = FRONTEND_DIST / "index.html"
    if index.is_file(): return FileResponse(index)
    return {"name": "RoadGuard AI", "docs": "/docs", "status": "ok"}


@app.get("/{asset_path:path}")
def frontend_asset(asset_path: str):
    """Serve the built SPA in the single-container demo deployment."""
    if asset_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")
    root = FRONTEND_DIST.resolve()
    requested = (root / asset_path).resolve()
    if requested != root and root not in requested.parents:
        raise HTTPException(status_code=404, detail="Not found")
    if requested.is_file(): return FileResponse(requested)
    index = root / "index.html"
    if index.is_file(): return FileResponse(index)
    raise HTTPException(status_code=404, detail="Frontend build not found")
