import logging
import os
import time
import hashlib
import json
import copy
from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

from fastapi import Body, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import agents, integrations, store
from .models import Incident, OfficerRejection, OfficerVerification, OperatorLogin, PublicReport
from .revisions import evidence_revision, report_revision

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


def _invalidate_changed_report(incident: dict[str, Any]) -> dict[str, Any]:
    """Revoke attestations and decisions when their source report facts changed."""
    current_revision = report_revision(incident)
    previous_revision = incident.get("report_fingerprint")
    if previous_revision == current_revision:
        return incident

    incident["report_fingerprint"] = current_revision
    incident["verification"] = "unverified"
    incident["location_verified"] = False
    incident["verified_by"] = None
    incident.pop("verified_at", None)
    incident["routes"] = []
    incident["route_version"] = int(incident.get("route_version", 0)) + 1
    incident["route_request_id"] = None
    incident.pop("verification_in_progress", None)
    incident["alert_state"] = "draft"
    incident["external_dispatch"] = "not_configured"
    for field in ("approved_by", "alert_approved_at", "approval_binding"):
        incident.pop(field, None)
    old_sources = incident.get("evidence_provenance", [])
    incident["evidence_provenance"] = [item for item in old_sources
                                       if item.get("source") not in ("authorized_traffic_police", "google_routes_api")
                                       and not str(item.get("id", "")).startswith("report:")]
    incident["evidence_provenance"].append({
        "id": f"report:{current_revision[:16]}", "source": "public_report",
        "trust": "unverified_claim", "fields": ["title", "location", "description", "reported_coordinates", "destination"],
        "report_revision": current_revision,
    })
    incident["trace"] = list(incident.get("trace", [])) + [{
        "id": uuid4().hex[:8], "agent": "Evidence Revision Guard", "kind": "report revision invalidation",
        "input": f"Stored report revision {str(previous_revision)[:16]}",
        "output": json.dumps({"status": "blocked", "report_revision": current_revision,
                              "verification": "invalidated", "routes": [], "approval": "invalidated"}),
        "observation": "Material report facts changed. Prior officer verification, route evidence, safety review and alert approval are no longer current; fresh police verification is required.",
        "state": "blocked", "at": datetime.now(timezone.utc).isoformat(),
    }]
    if incident.get("status") != "resolved":
        incident["status"] = "needs_verification"
    store.save(incident)
    return incident


def _get_incident(incident_id: str) -> dict[str, Any]:
    incident = store.get(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _invalidate_changed_report(incident)


def _latest_review(incident: dict[str, Any]) -> dict[str, Any] | None:
    return next((step for step in reversed(incident.get("trace", []))
                 if step.get("kind", "").startswith("review loop")), None)


def _approval_binding(incident: dict[str, Any], review: dict[str, Any] | None) -> dict[str, Any]:
    attestation = next((item for item in incident.get("evidence_provenance", [])
                        if item.get("id") == f"police-verification:{incident['id']}"), None)
    review_record = ({"id": review.get("id"), "output": review.get("output"), "state": review.get("state")}
                     if review else None)
    review_digest = hashlib.sha256(json.dumps(review_record, sort_keys=True).encode()).hexdigest() if review_record else None
    return {"report_revision": incident.get("report_fingerprint"),
            "evidence_revision": evidence_revision(incident),
            "verification_revision": attestation.get("report_revision") if attestation else None,
            "verification_time": attestation.get("verified_at") if attestation else None,
            "route_version": int(incident.get("route_version", 0)),
            "review_id": review.get("id") if review else None, "review_digest": review_digest}


def _approval_is_current(incident: dict[str, Any]) -> bool:
    return incident.get("approval_binding") == _approval_binding(incident, _latest_review(incident))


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
def health(request: Request) -> dict[str, Any]:
    # Vercel's runtime OIDC token is request-scoped; never return or log it.
    oidc_token = request.headers.get("x-vercel-oidc-token")
    states = integrations.service_status(oidc_token=oidc_token)
    configured = all(states[k] for k in ("gemini", "maps", "routes", "firebase"))
    hosted = bool(os.getenv("VERCEL"))
    return {"ok": True, "mode": "live_credentials_configured" if configured else "demo", "hosted": hosted,
            "hosted_ai_policy": "built_in_synthetic_demo_only" if hosted else "local_configured_services",
            "services": states, "security": {"credentials_server_side_only": True, "external_alert_dispatch": False}}


@app.post("/api/auth/login")
async def operator_login(payload: OperatorLogin, request: Request) -> dict[str, Any]:
    _consume_quota(request, "operator_login", limit=20, window_seconds=86400, burst_limit=3)
    if not integrations.service_status()["firebase_auth_login"]:
        raise HTTPException(status_code=503, detail="Firebase operator sign-in is not configured")
    try:
        session = await integrations.firebase_sign_in(payload.email.strip(), payload.password)
    except integrations.FirebaseLoginError as exc:
        if exc.code == "invalid_credentials":
            raise HTTPException(status_code=401, detail="Email or password could not be verified") from exc
        raise HTTPException(status_code=503, detail="Firebase Authentication is temporarily unavailable") from exc
    return {"id_token": session["id_token"], "expires_in": session["expires_in"]}


@app.get("/api/incidents")
def list_incidents() -> dict[str, Any]:
    incidents = []
    for item in store.all_incidents():
        with store.incident_action_lock(item["id"]):
            incidents.append(_invalidate_changed_report(store.get(item["id"]) or item))
    return {"incidents": incidents}


@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str) -> dict[str, Any]:
    with store.incident_action_lock(incident_id):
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


async def _create_report(payload: PublicReport, *, simulation: bool = False, deterministic_simulation: bool = False,
                         gateway_token: str | None = None) -> dict[str, Any]:
    fingerprint = report_revision(payload.model_dump())
    evidence_ref = f"report:{fingerprint[:16]}"
    incident_id = "RG-" + uuid4().hex[:7].upper()
    evidence_provenance = [{"id": evidence_ref, "source": "public_report", "trust": "unverified_claim",
                            "fields": ["title", "location", "description", "reported_coordinates"]}]
    evidence_provenance.extend({"id": f"system:{kind}:{incident_id}", "source": "roadguard_application_state",
                               "trust": "system_record", "fields": [field]}
                              for kind, field in (("verification", "verification"), ("route-state", "route_data_status"), ("resolution", "resolution_status")))
    incident = Incident(id=incident_id, title=payload.title.strip(), location=payload.location.strip(),
                        description=payload.description.strip(), severity="High" if simulation else "Unverified",
                        status="reported", created_at=datetime.now(timezone.utc).isoformat(), lat=payload.lat, lng=payload.lng,
                        verification="unverified", source="synthetic_demo" if simulation else "public_report",
                        destination_lat=payload.destination_lat, destination_lng=payload.destination_lng,
                        report_fingerprint=fingerprint,
                        evidence_provenance=evidence_provenance).model_dump()

    with (nullcontext() if simulation else store.report_fingerprint_lock(fingerprint)):
        if not simulation:
            now = datetime.now(timezone.utc)
            duplicate = None
            for item in store.all_incidents():
                if item.get("source") != "public_report" or item.get("report_fingerprint") != fingerprint or item.get("status") == "resolved":
                    continue
                try:
                    created = datetime.fromisoformat(item.get("created_at", ""))
                    created = created.replace(tzinfo=timezone.utc) if created.tzinfo is None else created
                    if 0 <= (now - created).total_seconds() <= 900:
                        duplicate = item
                        break
                except (TypeError, ValueError):
                    continue
            if duplicate:
                with store.incident_action_lock(duplicate["id"]):
                    duplicate = store.get(duplicate["id"]) or duplicate
                    duplicate["duplicate_report_count"] = int(duplicate.get("duplicate_report_count", 0)) + 1
                    duplicate.setdefault("trace", []).append({
                        "id": uuid4().hex[:8], "agent": "Duplicate Report Guard", "kind": "duplicate intake gate",
                        "input": f"Fingerprint {fingerprint[:16]} matches {duplicate['id']}",
                        "output": json.dumps({"status": "blocked", "independent_evidence_added": False}),
                        "observation": "Exact normalized report duplicate; not counted as independent corroboration and no agent, route, or alert work was repeated.",
                        "state": "blocked", "at": datetime.now(timezone.utc).isoformat(),
                    })
                    store.save(duplicate)
                    duplicate["duplicate_submission"] = True
                    return duplicate
        store.save(incident)
    if simulation:
        incident = await agents.run_workflow(incident, simulation=True, deterministic_simulation=deterministic_simulation,
                                             gateway_token=gateway_token)
    else:
        incident = await agents.run_workflow(incident, simulation=False)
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
    duplicate = incident.pop("duplicate_submission", False)
    if duplicate:
        return JSONResponse(status_code=200, content={"incident": incident, "duplicate": True})
    return {"incident": incident}


@app.post("/api/demo/run", status_code=201)
async def run_demo(request: Request) -> dict[str, Any]:
    _consume_quota(request, "demo", limit=5, window_seconds=86400, burst_limit=2)
    payload = PublicReport(**integrations.SYNTHETIC_DEMO_REPORT)
    incident = await _create_report(payload, simulation=True, gateway_token=request.headers.get("x-vercel-oidc-token"))
    return {"incident": incident, "notice": "Synthetic simulation. No official alert was published."}


@app.post("/api/demo/simulate", status_code=201)
async def simulate_demo(request: Request) -> dict[str, Any]:
    _consume_quota(request, "demo_simulation", limit=20, window_seconds=86400, burst_limit=3)
    payload = PublicReport(**integrations.SYNTHETIC_DEMO_REPORT)
    incident = await _create_report(payload, simulation=True, deterministic_simulation=True)
    return {"incident": incident,
            "notice": "Scripted synthetic simulation only. No hosted AI, Routes, live traffic, or alert dispatch was called."}


@app.post("/api/incidents/{incident_id}/verify")
async def verify_incident(incident_id: str, request: Request, payload: OfficerVerification = Body(default=OfficerVerification()), authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _consume_quota(request, "verification", limit=10, window_seconds=86400, burst_limit=3)
    claims = _authority(authorization, ("traffic_police",))
    with store.incident_action_lock(incident_id):
        current = _get_incident(incident_id)
        if current.get("status") == "rejected":
            raise HTTPException(status_code=409, detail="Rejected reports are closed; submit a new report if new evidence changes the incident")
        attestation = next((item for item in current.get("evidence_provenance", [])
                            if item.get("id") == f"police-verification:{incident_id}"), None)
        confirm_pin = current.get("location_verified") is True or payload.confirm_reported_pin
        if (current.get("verification") == "verified" and current.get("location_verified") is confirm_pin
                and attestation and attestation.get("report_revision") == current.get("report_fingerprint")
                and not current.get("verification_in_progress")):
            return {"incident": current, "verified": True, "replayed": True}
        progress = current.get("verification_in_progress")
        if progress:
            try:
                started = datetime.fromisoformat(progress["started_at"])
                if (datetime.now(timezone.utc) - started).total_seconds() < 300:
                    raise HTTPException(status_code=409, detail="Verification workflow is already in progress")
            except (KeyError, TypeError, ValueError):
                raise HTTPException(status_code=409, detail="Verification workflow state is uncertain; retry after operator review")
        request_id = uuid4().hex
        report_revision = current.get("report_fingerprint")
        current["verification_in_progress"] = {"id": request_id, "started_at": datetime.now(timezone.utc).isoformat()}
        store.save(current)
        incident = copy.deepcopy(current)

    incident["verification"] = "verified"
    incident["verified_by"] = str(claims.get("uid", "authorized_operator"))
    incident["verified_at"] = datetime.now(timezone.utc).isoformat()
    incident["location_verified"] = bool(confirm_pin)
    existing_attestation = next((item for item in incident.setdefault("evidence_provenance", []) if item.get("id") == f"police-verification:{incident_id}"), None)
    attestation = {"id": f"police-verification:{incident_id}", "source": "authorized_traffic_police",
                   "trust": "authorized_attestation", "uid": str(claims.get("uid", "authorized_operator")),
                   "verified_at": incident["verified_at"], "report_revision": report_revision,
                   "fields": ["incident_identity", "report_revision"] + (["reported_coordinates"] if confirm_pin else [])}
    if existing_attestation:
        existing_attestation.update(attestation)
    else:
        incident["evidence_provenance"].append(attestation)
    if incident["status"] == "needs_verification": incident["status"] = "awaiting_review"
    try:
        incident = await agents.run_workflow(incident)
    except Exception:
        with store.incident_action_lock(incident_id):
            latest = _get_incident(incident_id)
            if (latest.get("verification_in_progress") or {}).get("id") == request_id:
                latest.pop("verification_in_progress", None)
                store.save(latest)
        raise

    with store.incident_action_lock(incident_id):
        latest = _get_incident(incident_id)
        if (latest.get("verification_in_progress") or {}).get("id") != request_id:
            if latest.get("report_fingerprint") != report_revision:
                route_step = next((step for step in reversed(incident.get("trace", []))
                                   if step.get("kind") == "tool call · google_routes.computeRoutes"), None)
                if route_step:
                    latest.setdefault("trace", []).append({
                        **route_step, "output": json.dumps({"status": "blocked", "routes": [], "report_revision": report_revision}),
                        "observation": "Incident report revision changed during the request; route payload discarded and fresh police verification is required.",
                        "state": "blocked",
                    })
                    store.save(latest)
            return {"incident": latest, "verified": latest.get("verification") == "verified", "replayed": False, "stale_workflow_discarded": True}
        if latest.get("report_fingerprint") != report_revision:
            latest.pop("verification_in_progress", None)
            store.save(latest)
            return {"incident": latest, "verified": False, "replayed": False, "stale_workflow_discarded": True}
        incident.pop("verification_in_progress", None)
        incident["verification"] = "verified"
        incident["verified_by"] = str(claims.get("uid", "authorized_operator"))
        incident["location_verified"] = bool(confirm_pin)
        store.save(incident)
        return {"incident": incident, "verified": True, "replayed": False}


@app.post("/api/incidents/{incident_id}/reject")
def reject_incident(incident_id: str, request: Request, payload: OfficerRejection, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _consume_quota(request, "rejection", limit=10, window_seconds=86400, burst_limit=3)
    claims = _authority(authorization, ("traffic_police",))
    with store.incident_action_lock(incident_id):
        incident = _get_incident(incident_id)
        if incident.get("verification_in_progress"):
            raise HTTPException(status_code=409, detail="Rejection blocked while verification is in progress")
        if incident.get("status") == "resolved":
            raise HTTPException(status_code=409, detail="Resolved incidents cannot be rejected")
        if incident.get("status") == "rejected":
            if incident.get("rejection_note") == payload.rejection_note.strip():
                return {"incident": incident, "rejected": True, "replayed": True}
            raise HTTPException(status_code=409, detail="Incident was already rejected; submit a new report for a new event")

        rejected_at = datetime.now(timezone.utc).isoformat()
        incident["status"] = "rejected"
        incident["verification"] = "rejected"
        incident["rejection_note"] = payload.rejection_note.strip()
        incident["rejected_by"] = str(claims.get("uid", "authorized_operator"))
        incident["rejected_at"] = rejected_at
        incident["location_verified"] = False
        incident["routes"] = []
        incident["route_version"] = int(incident.get("route_version", 0)) + 1
        incident["route_request_id"] = None
        incident["alert_state"] = "draft"
        incident["external_dispatch"] = "not_configured"
        for field in ("approved_by", "alert_approved_at", "approval_binding"):
            incident.pop(field, None)
        incident["evidence_provenance"] = [item for item in incident.get("evidence_provenance", [])
                                            if item.get("source") != "google_routes_api"]
        incident.setdefault("evidence_provenance", []).append({
            "id": f"police-rejection:{incident_id}:{incident.get('report_fingerprint', '')[:12]}",
            "source": "authorized_traffic_police", "trust": "authorized_attestation",
            "uid": incident["rejected_by"], "report_revision": incident.get("report_fingerprint"),
            "fields": ["incident_identity", "report_revision", "rejection_note"], "rejected_at": rejected_at,
        })
        incident.setdefault("trace", []).append({
            "id": uuid4().hex[:8], "agent": "Traffic Police Review", "kind": "authorized rejection",
            "input": f"Report revision {str(incident.get('report_fingerprint', ''))[:16]}",
            "output": json.dumps({"status": "rejected", "routes_cleared": True, "alerts": "not_published"}),
            "observation": f"Authorized traffic-police rejection recorded: {payload.rejection_note.strip()}",
            "state": "done", "at": rejected_at,
        })
        store.save(incident)
        try: integrations.persist_firestore(incident)
        except Exception: logging.exception("Firestore rejection mirror failed")
        return {"incident": incident, "rejected": True, "replayed": False}


@app.post("/api/incidents/{incident_id}/approve-alerts")
def approve_alerts(incident_id: str, payload: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
    initial = store.get(incident_id)
    if not initial:
        raise HTTPException(status_code=404, detail="Incident not found")
    claims = None
    needs_authority = initial.get("source") != "synthetic_demo" or integrations.service_status()["firebase"]
    if needs_authority:
        claims = _authority(authorization, ("traffic_police", "alert_approver"))
    with store.incident_action_lock(incident_id):
        incident = _get_incident(incident_id)
        if payload.get("approved") is not True:
            raise HTTPException(status_code=400, detail="Set approved=true to record the review decision")
        if incident.get("alert_state") == "approved_simulated":
            if _approval_is_current(incident):
                return {"incident": incident, "published": False, "channels": "simulation_only", "replayed": True}
            incident["alert_state"] = "draft"
            for field in ("approved_by", "alert_approved_at", "approval_binding"):
                incident.pop(field, None)
            store.save(incident)
            raise HTTPException(status_code=409, detail="Prior alert approval is stale for the current evidence revision; review and approve again")
        if incident.get("source") != "synthetic_demo":
            attestation = next((item for item in incident.get("evidence_provenance", [])
                                if item.get("id") == f"police-verification:{incident_id}"), None)
            if (incident.get("verification") != "verified" or not attestation
                    or attestation.get("report_revision") != incident.get("report_fingerprint")):
                raise HTTPException(status_code=409, detail="Alert approval blocked: authorized traffic-police verification is required")
            review_step = _latest_review(incident)
            try:
                review_output = json.loads(review_step.get("output", "{}")) if review_step else {}
                review_ready = (bool(review_output.get("ready_for_human_review"))
                                and review_output.get("report_revision") == incident.get("report_fingerprint")
                                and review_output.get("evidence_revision") == evidence_revision(incident)
                                and review_output.get("verification_revision") == attestation.get("report_revision")
                                and review_output.get("route_version") == incident.get("route_version"))
            except (ValueError, TypeError, AttributeError):
                review_ready = False
            if not review_ready:
                raise HTTPException(status_code=409, detail="Alert approval blocked: safety review is absent or failed; inspect the agent trace")
        incident["approved_by"] = str(claims.get("uid", "authorized_operator")) if needs_authority else "local_human_demo_review"
        incident["alert_state"] = "approved_simulated"
        incident["alert_approved_at"] = datetime.now(timezone.utc).isoformat()
        incident["external_dispatch"] = "not_configured"
        incident["approval_binding"] = _approval_binding(incident, _latest_review(incident))
        store.save(incident)
        return {"incident": incident, "published": False, "channels": "simulation_only", "replayed": False}


@app.post("/api/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: str, payload: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
    initial = store.get(incident_id)
    if not initial:
        raise HTTPException(status_code=404, detail="Incident not found")
    note = str(payload.get("resolution_note", "")).strip()
    if len(note) < 8 or len(note) > 500:
        raise HTTPException(status_code=400, detail="A resolution note of 8–500 characters is required")
    needs_authority = initial.get("source") != "synthetic_demo" or integrations.service_status()["firebase"]
    claims = None
    if needs_authority:
        claims = _authority(authorization, ("traffic_police",))
    with store.incident_action_lock(incident_id):
        incident = _get_incident(incident_id)
        if incident.get("verification_in_progress"):
            raise HTTPException(status_code=409, detail="Resolution blocked while incident verification is in progress")
        if incident.get("status") == "rejected":
            raise HTTPException(status_code=409, detail="Rejected reports cannot be resolved; submit a new report if the event is confirmed")
        if incident.get("status") == "resolved":
            if incident.get("resolution_note") == note:
                return {"incident": incident, "resolved": True, "replayed": True}
            raise HTTPException(status_code=409, detail="Incident is already resolved; submit a new report for a new event")
        incident["resolved_by"] = str(claims.get("uid", "authorized_operator")) if needs_authority else "local_human_demo_review"
        incident["resolution_note"] = note
        incident["resolved_at"] = datetime.now(timezone.utc).isoformat()
        incident["status"] = "resolved"
        store.save(incident)
        try: integrations.persist_firestore(incident)
        except Exception: logging.exception("Firestore resolution mirror failed")
        return {"incident": incident, "resolved": True, "replayed": False}


if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


@app.get("/")
def root():
    index = FRONTEND_DIST / "index.html"
    if index.is_file(): return FileResponse(index, headers={"Cache-Control": "no-store, no-cache, must-revalidate"})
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
    if index.is_file(): return FileResponse(index, headers={"Cache-Control": "no-store, no-cache, must-revalidate"})
    raise HTTPException(status_code=404, detail="Frontend build not found")
