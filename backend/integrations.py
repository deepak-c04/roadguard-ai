"""Real, server-side integrations. No credentials are sent to the browser."""
import json
import os
from typing import Any
import httpx
from .revisions import report_revision

GEMINI_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
MAPS_KEY = os.getenv("GOOGLE_MAPS_API_KEY")
ROUTES_KEY = os.getenv("GOOGLE_ROUTES_API_KEY") or MAPS_KEY
FIREBASE_PROJECT = os.getenv("FIREBASE_PROJECT_ID")
FIREBASE_WEB_API_KEY = os.getenv("FIREBASE_WEB_API_KEY")
VERCEL_GATEWAY_MODEL = "nvidia/nemotron-3.5-lightning-free"
VERCEL_GATEWAY_URL = "https://ai-gateway.vercel.sh/v1/chat/completions"
MAX_GATEWAY_PROMPT_CHARS = 5000
MAX_GATEWAY_OUTPUT_TOKENS = 512
LOCAL_OLLAMA_MODEL = "qwen3.5:9b"
LOCAL_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
LOCAL_OLLAMA_ANALYZER_INSTRUCTION = "Extract only facts explicitly present in a public accident report. Do not infer casualties, causes, or road closures."
MAX_OLLAMA_PROMPT_CHARS = 5000
MAX_OLLAMA_OUTPUT_CHARS = 4000
MAX_OLLAMA_OUTPUT_TOKENS = 256
SYNTHETIC_DEMO_REPORT = {
    "title": "Two-vehicle collision",
    "location": "Tank Bund Road, near Hussain Sagar",
    "description": "Synthetic demo report: two vehicles are stopped near the curb. No injury or lane closure has been verified.",
    "lat": 17.4239,
    "lng": 78.4738,
}

_firebase_app: Any = None
_firestore: Any = None
_firebase_error: str | None = None


def local_ollama_enabled() -> bool:
    """Opt-in local-only provider. Hosted deployments cannot enable this path."""
    return bool(not os.getenv("VERCEL") and os.getenv("ROADGUARD_LOCAL_OLLAMA_ENABLED", "").lower() == "true")


def is_builtin_synthetic_demo(incident: dict[str, Any] | None) -> bool:
    return bool(incident and incident.get("source") == "synthetic_demo"
                and all(incident.get(key) == value for key, value in SYNTHETIC_DEMO_REPORT.items()))


def init_firebase() -> None:
    global _firebase_app, _firestore, _firebase_error
    if not FIREBASE_PROJECT:
        _firebase_error = "FIREBASE_PROJECT_ID is not configured"
        return
    try:
        import firebase_admin
        from firebase_admin import credentials, firestore
        if not firebase_admin._apps:
            credential_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
            service_account_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
            if service_account_json:
                credential = credentials.Certificate(json.loads(service_account_json))
            else:
                credential = credentials.Certificate(credential_path) if credential_path else credentials.ApplicationDefault()
            _firebase_app = firebase_admin.initialize_app(credential, {"projectId": FIREBASE_PROJECT})
        else:
            _firebase_app = firebase_admin.get_app()
        _firestore = firestore.client(app=_firebase_app)
        _firebase_error = None
    except Exception as exc:
        _firebase_error = f"Firebase initialization failed: {type(exc).__name__}"


def service_status(*, oidc_token: str | None = None) -> dict[str, Any]:
    gateway = ai_gateway_ready(oidc_token=oidc_token)
    hosted = bool(os.getenv("VERCEL"))
    gemini_available = bool(GEMINI_KEY) and not hosted
    return {
        "gemini": gemini_available,
        "vercel_ai_gateway": gateway,
        "local_ollama": local_ollama_enabled(),
        "maps": bool(MAPS_KEY),
        "routes": bool(ROUTES_KEY),
        "firebase": _firestore is not None,
        "firebase_auth_login": bool(FIREBASE_WEB_API_KEY and _firebase_app is not None),
        "status": {
            "gemini": "configured" if gemini_available else "not_available_in_hosted_runtime" if hosted and GEMINI_KEY else "not_configured",
            "vercel_ai_gateway": "ready_synthetic_demo_only" if gateway else "not_configured_or_not_confirmed",
            "local_ollama": "enabled_local_only_call_unverified" if local_ollama_enabled() else "not_enabled",
            "maps": "configured" if MAPS_KEY else "not_configured",
            "routes": "configured_call_unverified" if ROUTES_KEY else "not_configured",
            "firebase": "configured" if _firestore is not None else "not_configured",
            "firebase_auth_login": "configured" if FIREBASE_WEB_API_KEY and _firebase_app is not None else "not_configured",
            "firebase_detail": _firebase_error,
        },
    }


class FirebaseLoginError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def firebase_sign_in(email: str, password: str) -> dict[str, Any]:
    """Exchange operator credentials for a short-lived ID token; never persist either."""
    if not FIREBASE_WEB_API_KEY or _firebase_app is None:
        raise FirebaseLoginError("not_configured")
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={FIREBASE_WEB_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(url, json={"email": email, "password": password, "returnSecureToken": True})
    except httpx.HTTPError as exc:
        raise FirebaseLoginError("unavailable") from exc
    if response.status_code == 400:
        raise FirebaseLoginError("invalid_credentials")
    if response.status_code >= 400:
        raise FirebaseLoginError("unavailable")
    try:
        payload = response.json()
        token = payload["idToken"]
        uid = payload["localId"]
        expires_in = int(payload.get("expiresIn", 3600))
    except (KeyError, TypeError, ValueError) as exc:
        raise FirebaseLoginError("unavailable") from exc
    if not isinstance(token, str) or not token or not isinstance(uid, str) or not uid:
        raise FirebaseLoginError("unavailable")
    return {"id_token": token, "uid": uid, "expires_in": max(60, min(expires_in, 3600))}


def ai_gateway_ready(*, oidc_token: str | None = None) -> bool:
    """Only enable the fixed Free NVIDIA route after an explicit dashboard check."""
    return bool(
        os.getenv("VERCEL")
        and (oidc_token or os.getenv("VERCEL_OIDC_TOKEN"))
        and os.getenv("ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED", "").lower() == "true"
    )


async def generate_local_ollama(*, instruction: str, context: dict[str, Any]) -> dict[str, Any]:
    """Run one bounded, local-only inference for the exact built-in synthetic report."""
    if not local_ollama_enabled():
        raise RuntimeError("Local Ollama is not enabled for this non-hosted process")
    incident = context.get("incident") or {}
    if not is_builtin_synthetic_demo(incident):
        raise RuntimeError("Local Ollama accepts only the exact built-in synthetic incident fixture")
    if instruction != LOCAL_OLLAMA_ANALYZER_INSTRUCTION:
        raise RuntimeError("Local Ollama is limited to the fixed Accident Report Analyzer instruction")

    handoff = context.get("handoff") or {}
    expected_fingerprint = report_revision(SYNTHETIC_DEMO_REPORT)
    report_ref = f"report:{expected_fingerprint[:16]}"
    if incident.get("report_fingerprint") != expected_fingerprint or report_ref not in handoff.get("evidence", []):
        raise RuntimeError("Local Ollama requires the registered source ID for the exact synthetic fixture")
    evidence = [report_ref]
    safe_context = {
        "incident": {**SYNTHETIC_DEMO_REPORT, "source": "synthetic_demo"},
        "goal": "Coordinate a safe response using only the bundled synthetic incident report.",
        "evidence_ids": evidence,
        "traffic_police_verified": False,
        "routes": [],
        "external_alert_dispatch": False,
    }
    prompt = json.dumps({
        "instruction": instruction[:500],
        "context": safe_context,
        "requirements": [
            "Return only a JSON object with summary, confidence, evidence, and needs_review.",
            "Cite one or more exact evidence_ids; never invent an ID or add facts absent from the report.",
            "Set needs_review to true. Do not claim police verification, routes, live traffic, or alert publication.",
        ],
    }, ensure_ascii=False)
    if len(prompt) > MAX_OLLAMA_PROMPT_CHARS:
        raise ValueError("Local Ollama prompt exceeds the configured size limit")
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "maxLength": 700},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "evidence": {"type": "array", "items": {"type": "string", "enum": evidence}, "minItems": 1, "maxItems": 4},
            "needs_review": {"type": "boolean", "const": True},
        },
        "required": ["summary", "confidence", "evidence", "needs_review"],
        "additionalProperties": False,
    }
    body = {
        "model": LOCAL_OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": "You are the Accident Report Analyzer in a safety-critical demo. Follow the JSON schema and safety requirements exactly."},
            {"role": "user", "content": prompt},
        ],
        "format": schema,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": MAX_OLLAMA_OUTPUT_TOKENS},
    }
    # Fixed loopback URL, disabled environment proxies, no redirects, no retry, no remote fallback.
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=2.0), trust_env=False, follow_redirects=False) as client:
        response = await client.post(LOCAL_OLLAMA_URL, json=body, headers={"Content-Type": "application/json"})
    if response.status_code >= 400:
        raise RuntimeError(f"Local Ollama returned HTTP {response.status_code}")
    try:
        payload = response.json()
        content = payload["message"]["content"]
        used_model = payload["model"]
        completed = payload["done"]
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Local Ollama returned an invalid response") from exc
    if used_model != LOCAL_OLLAMA_MODEL or completed is not True:
        raise RuntimeError("Local Ollama did not complete the pinned local model request")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_OLLAMA_OUTPUT_CHARS:
        raise RuntimeError("Local Ollama returned empty or over-limit output")
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError) as exc:
        raise RuntimeError("Local Ollama returned invalid structured JSON") from exc
    if (not isinstance(data, dict) or set(data) != {"summary", "confidence", "evidence", "needs_review"}
            or not isinstance(data.get("summary"), str) or len(data["summary"]) > 700
            or isinstance(data.get("confidence"), bool) or not isinstance(data.get("confidence"), (int, float))
            or not 0 <= data["confidence"] <= 1 or data.get("needs_review") is not True
            or not isinstance(data.get("evidence"), list) or not 1 <= len(data["evidence"]) <= 4
            or any(not isinstance(ref, str) or ref not in evidence for ref in data["evidence"])):
        raise RuntimeError("Local Ollama response failed structured safety validation")
    return {"content": content, "model": used_model, "done": completed,
            "total_duration_ns": payload.get("total_duration")}


async def generate_gateway_text(*, instruction: str, context: dict[str, Any], oidc_token: str | None = None) -> str:
    """Call the pinned Vercel AI Gateway route; never use another model/provider."""
    if not ai_gateway_ready(oidc_token=oidc_token):
        raise RuntimeError("Vercel AI Gateway Free route is not confirmed")
    incident = context.get("incident") or {}
    if incident.get("source") != "synthetic_demo" or not all(incident.get(key) == value for key, value in SYNTHETIC_DEMO_REPORT.items()):
        raise RuntimeError("Hosted AI accepts only the built-in synthetic incident fixture")
    # Vercel supplies this request-scoped header at runtime. The environment
    # variable remains useful for local `vercel env pull` development only.
    token = oidc_token or os.environ["VERCEL_OIDC_TOKEN"]
    handoff = context.get("handoff") or {}
    findings = handoff.get("prior_findings") or {}
    safe_context = {
        "incident": {**SYNTHETIC_DEMO_REPORT, "source": "synthetic_demo"},
        "verified": bool(context.get("verified")),
        "mode": "synthetic_demo",
        "handoff": {
            "goal": str(handoff.get("goal", ""))[:240],
            "evidence": [str(item)[:240] for item in handoff.get("evidence", [])[:4]],
            "prior_findings": {str(key)[:80]: json.dumps(value, ensure_ascii=False)[:240] for key, value in list(findings.items())[:6]},
        },
        "routes": [{key: route.get(key) for key in ("duration", "distance_meters", "description", "source")} for route in context.get("routes", [])[:3]],
    }
    prompt = json.dumps({"instruction": instruction[:500], "context": safe_context}, ensure_ascii=False)
    if len(prompt) > MAX_GATEWAY_PROMPT_CHARS:
        raise ValueError("Synthetic AI prompt exceeds the configured size limit")
    body = {
        "model": VERCEL_GATEWAY_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MAX_GATEWAY_OUTPUT_TOKENS,
        "temperature": 0.1,
        "providerOptions": {"gateway": {"only": ["nvidia"]}},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            VERCEL_GATEWAY_URL,
            json=body,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
    if response.status_code >= 400:
        raise RuntimeError(f"Vercel AI Gateway returned HTTP {response.status_code}")
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("Vercel AI Gateway returned an invalid response") from exc
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Vercel AI Gateway returned no text")
    return content[:4000]


async def compute_routes(origin: tuple[float, float], destination: tuple[float, float]) -> dict[str, Any]:
    """Call Google Routes API or return an explicit unavailable state."""
    if not ROUTES_KEY:
        return {"status": "unavailable", "reason": "Google Routes API key is not configured", "routes": []}
    payload = {
        "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
        "destination": {"location": {"latLng": {"latitude": destination[0], "longitude": destination[1]}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "computeAlternativeRoutes": True,
        "languageCode": "en-US",
        "units": "METRIC",
    }
    headers = {"X-Goog-Api-Key": ROUTES_KEY, "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline,routes.description"}
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.post("https://routes.googleapis.com/directions/v2:computeRoutes", json=payload, headers=headers)
        if response.status_code >= 400:
            return {"status": "error", "reason": f"Google Routes returned HTTP {response.status_code}", "routes": []}
        data = response.json()
    routes = [{
        "duration": route.get("duration"), "distance_meters": route.get("distanceMeters"),
        "description": route.get("description", "Google Routes option"),
        "polyline": (route.get("polyline") or {}).get("encodedPolyline"), "source": "Google Routes API",
    } for route in data.get("routes", [])]
    return {"status": "live" if routes else "no_routes", "routes": routes}


async def fetch_static_map(lat: float, lng: float, encoded_route: str | None = None) -> tuple[bytes, str]:
    """Fetch Google Static Maps imagery without exposing its API key to the browser."""
    if not MAPS_KEY:
        raise RuntimeError("Google Maps API key is not configured")
    params = {
        "center": f"{lat},{lng}", "zoom": "14", "size": "900x380", "scale": "2",
        "maptype": "roadmap", "markers": f"color:red|{lat},{lng}", "key": MAPS_KEY,
    }
    if encoded_route:
        params["path"] = f"color:0x23B889|weight:5|enc:{encoded_route}"
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get("https://maps.googleapis.com/maps/api/staticmap", params=params)
    if response.status_code >= 400 or not response.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError("Google Static Maps did not return an image")
    return response.content, response.headers["content-type"]


def verify_firebase_token(token: str) -> dict[str, Any]:
    if _firebase_app is None:
        raise RuntimeError("Firebase Auth is not configured")
    from firebase_admin import auth
    return auth.verify_id_token(token, app=_firebase_app, check_revoked=True)


def persist_firestore(incident: dict[str, Any]) -> str:
    """Mirror a record to Firestore when connected; SQLite is the local source of truth."""
    if _firestore is None:
        return "not_configured"
    _firestore.collection("roadguard_incidents").document(incident["id"]).set(incident)
    return "written"
