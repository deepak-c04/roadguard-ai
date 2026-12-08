"""Six specialist handoffs with a bounded coordinator loop and honest fallbacks."""
import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from . import integrations, store
from .models import Handoff

SPECIALISTS = [
    ("Accident Report Analyzer", "Extract only facts explicitly present in a public accident report. Do not infer casualties, causes, or road closures."),
    ("Verification Assistant", "Assess what evidence is present and whether an authorized traffic-police verification exists. Never convert an unverified report into a verified fact."),
    ("Traffic Impact Analyzer", "Describe traffic impacts only when supported by verified inputs or live data. Otherwise state that impact is unknown."),
    ("Alternative Route Planner", "Use only route results supplied by Google Routes API. If none are supplied, say route options are unavailable; never invent routes or conditions."),
    ("Alert Coordinator", "Prepare concise draft wording from verified facts. Do not publish or imply a message has been sent. Mark unsupported details for review."),
    ("Incident Resolution Agent", "Determine whether resolution evidence exists. Do not close the incident without an authorized resolution note."),
]
MAX_HANDOFFS = 6
MAX_REVIEW_PASSES = 1


def _parse_json(text: str) -> dict[str, Any]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"summary": text}
    except (ValueError, TypeError):
        return {"summary": text[:1200]}


async def _adk_specialist(name: str, instruction: str, context: dict[str, Any]) -> dict[str, Any]:
    """One bounded ADK LlmAgent invocation. No browser-side model access."""
    if integrations.GEMINI_KEY:
        os.environ.setdefault("GOOGLE_API_KEY", integrations.GEMINI_KEY)
    from google.adk.agents import LlmAgent
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    agent = LlmAgent(
        name="roadguard_" + re.sub(r"\W+", "_", name.lower()).strip("_"),
        model=os.getenv("ROADGUARD_GEMINI_MODEL", "gemini-2.5-flash"),
        description=name,
        instruction=instruction + " Return a short JSON object with keys summary, confidence, evidence, and needs_review. Never claim to call an external service.",
    )
    service = InMemorySessionService()
    app_name, user_id, session_id = "roadguard", "incident-operator", str(uuid4())
    await service.create_session(app_name=app_name, user_id=user_id, session_id=session_id)
    runner = Runner(agent=agent, app_name=app_name, session_service=service)
    message = types.Content(role="user", parts=[types.Part(text=json.dumps(context)[:6000])])
    outputs: list[str] = []
    async with asyncio.timeout(24):
        async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=message):
            if getattr(event, "is_final_response", lambda: False)():
                for part in getattr(getattr(event, "content", None), "parts", []) or []:
                    if getattr(part, "text", None): outputs.append(part.text)
    if not outputs:
        raise RuntimeError("ADK returned no final response")
    return _parse_json("\n".join(outputs))


async def _gateway_specialist(name: str, instruction: str, context: dict[str, Any]) -> dict[str, Any]:
    """Vercel deployment adapter; caller must supply the built-in synthetic demo only."""
    text = await integrations.generate_gateway_text(instruction=instruction, context=context)
    return _parse_json(text)


def _step(agent: str, kind: str, input_text: str, output: Any, observation: str, state: str = "done") -> dict[str, Any]:
    return {"id": str(uuid4())[:8], "agent": agent, "kind": kind, "input": input_text[:500],
            "output": json.dumps(output, ensure_ascii=False)[:1000] if not isinstance(output, str) else output[:1000],
            "observation": observation[:500], "state": state, "at": datetime.now(timezone.utc).isoformat()}


async def run_workflow(incident: dict[str, Any], *, simulation: bool = False) -> dict[str, Any]:
    trace: list[dict[str, Any]] = []
    findings: dict[str, Any] = {}
    routes: list[dict[str, Any]] = []
    live_gateway = simulation and integrations.ai_gateway_ready()
    gateway_failed = False
    live_ai = bool(integrations.GEMINI_KEY) and not simulation and not os.getenv("VERCEL")
    verified = incident.get("verification") == "verified"
    for index, (name, instruction) in enumerate(SPECIALISTS[:MAX_HANDOFFS]):
        handoff = Handoff(incident_id=incident["id"], goal="coordinate a safe response using evidence only",
                          evidence=[incident.get("description", ""), "authorized police verification" if verified else "verification absent"],
                          prior_findings=findings, status="ready" if verified else "needs_review")
        context = {"handoff": handoff.model_dump(),
                   "incident": {k: incident.get(k) for k in ["id", "title", "location", "description", "lat", "lng", "source"]},
                   "verified": verified, "routes": routes, "mode": "synthetic_demo" if simulation else ("live_ai" if live_ai else "live_services_unavailable")}
        handoff_input = f"Handoff {index + 1}/6 · {name} · Goal: {handoff.goal}"
        start = time.monotonic()
        try:
            if live_gateway and gateway_failed:
                output = {"status": "unavailable", "reason": "Pinned NVIDIA Free route failed; remaining model calls were stopped without fallback"}
                observation = "The first Gateway request failed. No alternate provider/model or further request was attempted."
                state = "blocked"
            elif live_gateway:
                output = await _gateway_specialist(name, instruction, context)
                observation = "Synthetic demo fixture only; Vercel AI Gateway used its pinned Free NVIDIA route. Verify current provider terms before any use."
                state = "done"
            elif live_ai:
                output: dict[str, Any] = await _adk_specialist(name, instruction, context)
                observation = "ADK specialist returned a live Gemini-backed response; review its evidence before action."
                state = "done"
            elif simulation:
                output = _demo_output(index, incident, verified)
                observation = "Synthetic demo simulation only; no external model, authority, routing or dispatch was called."
                state = "simulated"
            else:
                output = {"status": "unavailable", "reason": "Gemini/ADK credentials are not configured for this request"}
                observation = "No model call was made. Live reports are never sent to the hosted Free AI route."
                state = "blocked"
            findings[name] = output
            trace.append(_step(name, "specialist handoff", handoff_input, output,
                               observation + f" Bounded invocation: {min(time.monotonic()-start, 24):.1f}s.", state))
            if index == 4:
                alert = findings.get("Alert Coordinator", {})
                alert_text = json.dumps(alert, ensure_ascii=False).lower()
                unsupported_route_claim = any(term in alert_text for term in ("route option", "alternate route", "detour", "faster route")) and not routes
                attempted_publication = alert.get("published") is True
                review = {"pass": 1, "max_passes": MAX_REVIEW_PASSES,
                          "ready_for_human_review": verified and not unsupported_route_claim and not attempted_publication,
                          "blocked_until_traffic_police_verification": not verified,
                          "unsupported_route_claim": unsupported_route_claim, "publication_attempt": attempted_publication}
                trace.append(_step("Human Safety Review Loop", "review loop · pass 1/1", "Check the Alert Coordinator draft against verification and actual route evidence", review,
                                   "Draft held for human approval; publishing is disabled. Unsupported route claims or any publication attempt fail this review.",
                                   "done" if review["ready_for_human_review"] else "blocked"))
        except Exception as exc:
            if live_gateway:
                gateway_failed = True
            output = {"status": "error", "reason": f"{type(exc).__name__}; retry after checking service configuration"}
            findings[name] = output
            trace.append(_step(name, "specialist handoff", handoff_input, output,
                               "Agent failed safely; no downstream action is authorized. Retry is bounded to one call per specialist.", "blocked"))
        if index == 2:
            if not verified:
                trace.append(_step("Alternative Route Planner", "route authorization gate", "Waiting for authorized traffic-police verification", {"status": "blocked", "routes": []},
                                   "No route recommendation produced before an authorized officer verifies the incident.", "blocked"))
            elif incident.get("destination_lat") is not None and incident.get("destination_lng") is not None:
                result = await integrations.compute_routes((incident["lat"], incident["lng"]), (incident["destination_lat"], incident["destination_lng"]))
                routes = result.get("routes", [])
                trace.append(_step("Alternative Route Planner", "tool call · google_routes.computeRoutes", json.dumps({"origin": [incident["lat"], incident["lng"]], "destination": [incident["destination_lat"], incident["destination_lng"]]}), result,
                                   "Live Google Routes response received." if result["status"] == "live" else f"No route generated: {result.get('reason', 'API returned no routes')}.", "done" if result["status"] in ("live", "no_routes") else "blocked"))
            else:
                trace.append(_step("Alternative Route Planner", "route request gate", "Waiting for an explicitly requested destination", {"status": "not_requested", "routes": []},
                                   "No destination was supplied, so Routes API was not called and no path was fabricated.", "blocked"))
        if index == 4:
            output = {"tool": "sqlite.persist_incident", "record_id": incident["id"], "result": "updated"}
            store.save(incident)
            fs = integrations.persist_firestore(incident)
            output["firestore"] = fs
            trace.append(_step(name, "tool call · persist incident", json.dumps({"record_id": incident["id"], "status": incident.get("status")}), output,
                               "Incident record persisted to local SQLite." + (" Firestore mirror written." if fs == "written" else " Firestore is not configured."), "done"))
    incident["trace"] = trace
    incident["routes"] = routes
    incident["status"] = "awaiting_review" if simulation else ("needs_verification" if not verified else "awaiting_review")
    incident["alert_state"] = "pending" if simulation else "draft"
    live_agent_success = any(x["kind"] == "specialist handoff" and x["state"] == "done" for x in trace)
    incident["mode"] = ("live_ai_synthetic_demo" if live_gateway and live_agent_success else "synthetic_demo") if simulation else ("live_ai" if live_agent_success else "live_services_unavailable")
    incident["workflow_bounded"] = len(SPECIALISTS[:MAX_HANDOFFS]) == MAX_HANDOFFS
    return incident


def _demo_output(index: int, incident: dict[str, Any], verified: bool) -> dict[str, Any]:
    messages = [
        {"summary": "Synthetic two-vehicle collision report near Hussain Sagar; no injuries or blocked lanes asserted.", "confidence": 0.94, "evidence": ["synthetic seed data"], "needs_review": True},
        {"summary": "No traffic-police verification token or authority evidence in this demo.", "confidence": 0, "evidence": [], "needs_review": True},
        {"summary": "Traffic impact is unknown; no verified closure or live traffic feed is available.", "confidence": 0, "evidence": [], "needs_review": True},
        {"summary": "No route recommendation: this synthetic incident is unverified, so Google Routes did not run.", "routes": [], "needs_review": True},
        {"summary": "Draft only: Incident reported near Hussain Sagar. Please follow on-site traffic-police directions.", "published": False, "channels": ["simulated"], "needs_review": True},
        {"summary": "Incident remains open; no authorized resolution evidence supplied.", "resolved": False, "needs_review": True},
    ]
    return messages[index]
