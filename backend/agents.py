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
from .revisions import evidence_revision, report_revision

SPECIALISTS = [
    ("Accident Report Analyzer", integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION),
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
        instruction=instruction + " Return a short JSON object with keys summary, confidence, evidence, and needs_review. In evidence, cite only exact source IDs from handoff.evidence_provenance; never invent source IDs. Never claim to call an external service.",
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


async def _gateway_specialist(name: str, instruction: str, context: dict[str, Any], *, oidc_token: str | None = None) -> dict[str, Any]:
    """Vercel deployment adapter; caller must supply the built-in synthetic demo only."""
    text = await integrations.generate_gateway_text(instruction=instruction, context=context, oidc_token=oidc_token)
    return _parse_json(text)


async def _ollama_specialist(name: str, instruction: str, context: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the one permitted local model call for the bundled synthetic report."""
    if name != SPECIALISTS[0][0]:
        raise RuntimeError("The single local Ollama inference is limited to Accident Report Analyzer")
    result = await integrations.generate_local_ollama(instruction=instruction, context=context)
    output = _parse_json(result["content"])
    if not isinstance(output.get("summary"), str) or output.get("needs_review") is not True:
        raise RuntimeError("Local Ollama response failed the required human-review schema")
    call = {"endpoint": integrations.LOCAL_OLLAMA_URL, "model": result["model"], "done": result["done"],
            "inference_count": 1, "output_chars": len(result["content"]),
            "total_duration_ns": result.get("total_duration_ns")}
    return output, call


def _step(agent: str, kind: str, input_text: str, output: Any, observation: str, state: str = "done") -> dict[str, Any]:
    return {"id": str(uuid4())[:8], "agent": agent, "kind": kind, "input": input_text[:500],
            "output": json.dumps(output, ensure_ascii=False)[:1000] if not isinstance(output, str) else output[:1000],
            "observation": observation[:500], "state": state, "at": datetime.now(timezone.utc).isoformat()}


def _stored_report_revision_matches(incident: dict[str, Any]) -> bool:
    stored = store.get(incident["id"])
    return stored is None or (stored.get("report_fingerprint") == incident.get("report_fingerprint")
                              and report_revision(stored) == incident.get("report_fingerprint"))


async def run_workflow(incident: dict[str, Any], *, simulation: bool = False, deterministic_simulation: bool = False,
                       gateway_token: str | None = None) -> dict[str, Any]:
    trace: list[dict[str, Any]] = []
    findings: dict[str, Any] = {}
    routes: list[dict[str, Any]] = []
    live_gateway = simulation and not deterministic_simulation and integrations.ai_gateway_ready(oidc_token=gateway_token)
    local_ollama_requested = simulation and not deterministic_simulation and integrations.local_ollama_enabled()
    local_ollama_fixture_matches = integrations.is_builtin_synthetic_demo(incident)
    live_ollama = local_ollama_requested and local_ollama_fixture_matches
    gateway_failed = False
    ollama_failed = False
    live_ai = bool(integrations.GEMINI_KEY) and not simulation and not os.getenv("VERCEL")
    verification_attestation = next((item for item in incident.get("evidence_provenance", [])
                                     if item.get("id") == f"police-verification:{incident['id']}"), None)
    report_revision = incident.get("report_fingerprint")
    verification_revision = verification_attestation.get("report_revision") if verification_attestation else None
    verified = incident.get("verification") == "verified" and verification_revision == report_revision
    location_verified = incident.get("location_verified") is True
    workflow_failure: str | None = ("local Ollama only accepts the exact built-in synthetic demo fixture"
                                     if local_ollama_requested and not local_ollama_fixture_matches else None)
    route_version = int(incident.get("route_version", 0))
    provenance = list(incident.get("evidence_provenance", []))
    if not provenance:
        fallback_ref = f"report:{(incident.get('report_fingerprint') or incident['id'])[:16]}"
        provenance = [{"id": fallback_ref, "source": "incident_report_fixture", "trust": "unverified_claim", "fields": ["report"]}]
    registered_ids = {str(item.get("id")) for item in provenance if item.get("id")}
    for kind, field in (("verification", "verification"), ("route-state", "route_data_status"), ("resolution", "resolution_status")):
        source_id = f"system:{kind}:{incident['id']}"
        if source_id not in registered_ids:
            provenance.append({"id": source_id, "source": "roadguard_application_state", "trust": "system_record", "fields": [field]})
    allowed_refs = {str(item.get("id")) for item in provenance if item.get("id")}
    if verified:
        allowed_refs.add(f"police-verification:{incident['id']}")
    for index, (name, instruction) in enumerate(SPECIALISTS[:MAX_HANDOFFS]):
        if workflow_failure:
            output = {"status": "blocked", "reason": f"Stopped after {workflow_failure}; no downstream agent request was made"}
            findings[name] = output
            trace.append(_step(name, "specialist handoff", f"Handoff {index + 1}/6 · {name}", output,
                               f"Blocked because an earlier required step failed: {workflow_failure}. Further model requests were not attempted.", "blocked"))
            if index == 2:
                trace.append(_step("Alternative Route Planner", "route fail-closed gate", "A required agent step failed", {"status": "blocked", "routes": []},
                                   f"Routes request blocked after {workflow_failure}.", "blocked"))
            if index == 4:
                review = {"pass": 1, "max_passes": MAX_REVIEW_PASSES, "ready_for_human_review": False,
                          "blocked_reason": workflow_failure, "publication_attempt": False}
                trace.append(_step("Human Safety Review Loop", "review loop · pass 1/1", "Stop review after failed specialist", review,
                                   f"Human review blocked because {workflow_failure}.", "blocked"))
                if _stored_report_revision_matches(incident):
                    store.save(incident)
                trace.append(_step(name, "tool call · persist incident", json.dumps({"record_id": incident["id"]}),
                                   {"tool": "sqlite.persist_incident", "record_id": incident["id"], "result": "updated"},
                                   "Only the blocked trace was persisted when its report revision remained current; no alert was dispatched.", "done"))
            continue
        handoff = Handoff(incident_id=incident["id"], goal="coordinate a safe response using evidence only",
                          evidence=sorted(allowed_refs), evidence_provenance=provenance,
                          prior_findings=findings, status="ready" if verified else "needs_review")
        context = {"handoff": handoff.model_dump(),
                   "incident": {k: incident.get(k) for k in ["id", "title", "location", "description", "lat", "lng", "source", "report_fingerprint"]},
                   "verified": verified, "routes": routes, "mode": "synthetic_demo" if simulation else ("live_ai" if live_ai else "live_services_unavailable")}
        handoff_input = f"Handoff {index + 1}/6 · {name} · Goal: {handoff.goal}"
        start = time.monotonic()
        ollama_call_attempted = False
        try:
            if deterministic_simulation:
                output = _demo_output(index, incident, verified)
                observation = "Scripted synthetic simulation only; no model inference, live traffic, Routes request, or alert dispatch was called."
                state = "simulated"
            elif live_gateway and gateway_failed:
                output = {"status": "unavailable", "reason": "Pinned NVIDIA Free route failed; remaining model calls were stopped without fallback"}
                observation = "The first Gateway request failed. No alternate provider/model or further request was attempted."
                state = "blocked"
            elif live_gateway:
                output = await _gateway_specialist(name, instruction, context, oidc_token=gateway_token)
                observation = "Synthetic demo fixture only; Vercel AI Gateway used its pinned Free NVIDIA route. Verify current provider terms before any use."
                state = "done"
            elif live_ai:
                output: dict[str, Any] = await _adk_specialist(name, instruction, context)
                observation = "ADK specialist returned a live Gemini-backed response; review its evidence before action."
                state = "done"
            elif live_ollama and index == 0:
                ollama_call_attempted = True
                output, ollama_call = await _ollama_specialist(name, instruction, context)
                trace.append(_step(name, "tool call · ollama.chat",
                                   json.dumps({"endpoint": integrations.LOCAL_OLLAMA_URL, "model": integrations.LOCAL_OLLAMA_MODEL,
                                               "fixture": "built-in synthetic demo", "prompt_limit_chars": integrations.MAX_OLLAMA_PROMPT_CHARS,
                                               "output_limit_tokens": integrations.MAX_OLLAMA_OUTPUT_TOKENS}), ollama_call,
                                   "One inference completed against the loopback Ollama service; no remote provider, Routes API, or alert channel was called.", "done"))
                observation = "One real local qwen3.5:9b inference reviewed the exact bundled synthetic report; registered evidence and police review are still required."
                state = "done"
            elif live_ollama:
                output = _demo_output(index, incident, verified)
                observation = "Rule-based synthetic follow-up; only the first specialist used one local Ollama inference. No further model request was made."
                state = "simulated"
            elif simulation:
                output = _demo_output(index, incident, verified)
                observation = "Synthetic demo simulation only; no external model, authority, routing or dispatch was called."
                state = "simulated"
            else:
                output = {"status": "unavailable", "reason": "Gemini/ADK credentials are not configured for this request"}
                observation = "No model call was made. Live reports are never sent to the hosted Free AI route."
                state = "blocked"
            citations = output.get("evidence", []) if isinstance(output, dict) else []
            unavailable_status = isinstance(output, dict) and output.get("status") in ("unavailable", "error")
            if (not isinstance(citations, list) or any(not isinstance(ref, str) or ref not in allowed_refs for ref in citations)
                    or (not citations and not unavailable_status)):
                invalid_refs = citations if isinstance(citations, list) else ["evidence must be a list of source IDs"]
                if not citations and not unavailable_status:
                    invalid_refs = ["at least one registered source ID is required"]
                output = {"status": "blocked", "reason": "Evidence provenance check failed", "unrecognized_source_ids": invalid_refs}
                workflow_failure = f"{name} cited evidence outside the incident provenance register"
                observation = "Decision blocked: cited evidence must use registered source IDs. No downstream model, route, or approval action may rely on this output."
                state = "blocked"
            findings[name] = output
            trace.append(_step(name, "specialist handoff", handoff_input, output,
                               observation + f" Bounded invocation: {min(time.monotonic()-start, 24):.1f}s.", state))
        except Exception as exc:
            if live_gateway:
                gateway_failed = True
            if live_ollama:
                ollama_failed = True
                if ollama_call_attempted:
                    trace.append(_step(name, "tool call · ollama.chat",
                                       json.dumps({"endpoint": integrations.LOCAL_OLLAMA_URL, "model": integrations.LOCAL_OLLAMA_MODEL,
                                                   "fixture": "built-in synthetic demo", "tool_attempted": True}),
                                       {"status": "failed", "error_type": type(exc).__name__},
                                       "The single allowed local tool attempt did not return validated output; no retry or remote-provider fallback was attempted.", "blocked"))
            timed_out = isinstance(exc, (TimeoutError, asyncio.TimeoutError))
            failure = f"{name} timed out" if timed_out else f"{name} failed ({type(exc).__name__})"
            workflow_failure = failure
            output = {"status": "error", "reason": "Specialist timed out; downstream actions stopped" if timed_out else "Specialist failed; downstream actions stopped"}
            findings[name] = output
            trace.append(_step(name, "specialist handoff", handoff_input, output,
                               f"Decision blocked because {failure}. No retry or downstream agent/tool action was attempted.", "blocked"))
        if index == 2:
            if workflow_failure:
                trace.append(_step("Alternative Route Planner", "route fail-closed gate", "A required agent step failed", {"status": "blocked", "routes": []},
                                   f"Routes request blocked after {workflow_failure}.", "blocked"))
            elif not verified:
                trace.append(_step("Alternative Route Planner", "route authorization gate", "Waiting for authorized traffic-police verification", {"status": "blocked", "routes": []},
                                   "No route recommendation produced before an authorized officer verifies the incident.", "blocked"))
            elif not location_verified:
                trace.append(_step("Alternative Route Planner", "route location-confirmation gate", "Police verification did not explicitly confirm the reported map pin", {"status": "blocked", "routes": []},
                                   "Routes request blocked: reported coordinates are user-supplied and not confirmed by traffic police.", "blocked"))
            elif incident.get("destination_lat") is not None and incident.get("destination_lng") is not None:
                try:
                    route_version += 1
                    route_request_id = uuid4().hex
                    incident["route_version"] = route_version
                    incident["route_request_id"] = route_request_id
                    result = await integrations.compute_routes((incident["lat"], incident["lng"]), (incident["destination_lat"], incident["destination_lng"]))
                    report_revision_matches = _stored_report_revision_matches(incident)
                    version_matches = result.get("route_version", route_version) == route_version
                    request_matches = result.get("request_id", route_request_id) == route_request_id
                    freshness_matches = version_matches and request_matches and report_revision_matches
                    routes = result.get("routes", []) if result.get("status") == "live" and freshness_matches else []
                    if not report_revision_matches:
                        workflow_failure = "incident report revision changed while the Routes request was in progress"
                    if routes:
                        route_ref = f"google-routes:{incident['id']}"
                        provenance.append({"id": route_ref, "source": "google_routes_api", "trust": "live_response",
                                           "report_revision": report_revision, "route_version": route_version,
                                           "fields": ["route_options", "report_revision", "route_version"]})
                        allowed_refs.add(route_ref)
                    response_record = {**result, "request_id": route_request_id, "route_version": route_version,
                                       "report_revision": report_revision, "freshness_matches": freshness_matches, "routes": routes}
                    observation = ("Live Google Routes response received for the current report revision and request version." if routes else
                                   "Incident report revision changed during the request; route payload discarded." if not report_revision_matches else
                                   "Route response version/request ID mismatch; stale route payload discarded." if not freshness_matches else
                                   f"No route recommendation accepted: {result.get('reason', 'response was unavailable, stale, or contained no current routes')}.")
                    trace.append(_step("Alternative Route Planner", "tool call · google_routes.computeRoutes", json.dumps({"origin": [incident["lat"], incident["lng"]], "destination": [incident["destination_lat"], incident["destination_lng"]], "request_id": route_request_id, "route_version": route_version}), response_record,
                                       observation, "done" if routes else "blocked"))
                except Exception as exc:
                    routes = []
                    trace.append(_step("Alternative Route Planner", "tool call · google_routes.computeRoutes", "Explicit destination supplied after police verification", {"status": "error", "routes": []},
                                       f"Routes request failed ({type(exc).__name__}); no route was displayed or inferred.", "blocked"))
            else:
                trace.append(_step("Alternative Route Planner", "route request gate", "Waiting for an explicitly requested destination", {"status": "not_requested", "routes": []},
                                   "No destination was supplied, so Routes API was not called and no path was fabricated.", "blocked"))
        if index == 4:
            if not _stored_report_revision_matches(incident):
                workflow_failure = "incident report revision changed during agent review"
            incident["routes"] = routes
            incident["evidence_provenance"] = provenance
            alert = findings.get("Alert Coordinator", {})
            alert_text = json.dumps(alert, ensure_ascii=False).lower()
            unsupported_route_claim = any(term in alert_text for term in ("route option", "alternate route", "detour", "faster route")) and not routes
            attempted_publication = alert.get("published") is True
            handoffs_so_far = [step for step in trace if step["kind"] == "specialist handoff"]
            all_required_steps_succeeded = workflow_failure is None and len(handoffs_so_far) == 5 and all(
                step["state"] in ("done", "simulated") for step in handoffs_so_far
            )
            review_ready = verified and all_required_steps_succeeded and not unsupported_route_claim and not attempted_publication
            blocked_reason = (workflow_failure or ("Traffic-police verification required" if not verified else
                              "Alert draft cites a route without live route data" if unsupported_route_claim else
                              "Alert agent attempted publication" if attempted_publication else "A required agent step was blocked"))
            review = {"pass": 1, "max_passes": MAX_REVIEW_PASSES, "ready_for_human_review": review_ready,
                      "report_revision": report_revision, "verification_revision": verification_revision,
                      "evidence_revision": evidence_revision(incident),
                      "route_version": int(incident.get("route_version", 0)),
                      "blocked_reason": None if review_ready else blocked_reason,
                      "blocked_until_traffic_police_verification": not verified,
                      "unsupported_route_claim": unsupported_route_claim, "publication_attempt": attempted_publication}
            trace.append(_step("Human Safety Review Loop", "review loop · pass 1/1", "Check evidence provenance, verification, route data and publication state", review,
                               "Draft held for human approval only after review passes; publishing remains disabled." + (f" Blocked because {blocked_reason}." if not review_ready else ""),
                               "done" if review_ready else "blocked"))
        if index == 4:
            output = {"tool": "sqlite.persist_incident", "record_id": incident["id"], "result": "updated"}
            revision_current = _stored_report_revision_matches(incident)
            if revision_current:
                store.save(incident)
                fs = integrations.persist_firestore(incident)
            else:
                fs = "skipped_stale_report_revision"
            output["firestore"] = fs
            trace.append(_step(name, "tool call · persist incident", json.dumps({"record_id": incident["id"], "status": incident.get("status")}), output,
                               "Incident record persisted to local SQLite." + (" Firestore mirror written." if fs == "written" else " Persistence skipped because the report revision changed." if fs == "skipped_stale_report_revision" else " Firestore is not configured."), "blocked" if not revision_current else "done"))
    incident["trace"] = trace
    incident["routes"] = routes
    incident["evidence_provenance"] = provenance
    incident["status"] = "awaiting_review" if simulation else ("needs_verification" if not verified else "awaiting_review")
    incident["alert_state"] = "pending" if simulation else "draft"
    live_agent_success = any(x["kind"] == "specialist handoff" and x["state"] == "done" for x in trace)
    if simulation:
        incident["mode"] = ("synthetic_simulation" if deterministic_simulation else
                             "local_ai_synthetic_demo" if live_ollama and live_agent_success else
                             "local_ollama_failed" if ollama_failed else
                             "local_ollama_blocked" if local_ollama_requested else
                             "live_ai_synthetic_demo" if live_gateway and live_agent_success else "synthetic_demo")
    else:
        incident["mode"] = "live_ai" if live_agent_success else "live_services_unavailable"
    incident["workflow_bounded"] = len(SPECIALISTS[:MAX_HANDOFFS]) == MAX_HANDOFFS
    return incident


def _demo_output(index: int, incident: dict[str, Any], verified: bool) -> dict[str, Any]:
    report_ref = f"report:{(incident.get('report_fingerprint') or incident['id'])[:16]}"
    verification_ref = f"system:verification:{incident['id']}"
    route_ref = f"system:route-state:{incident['id']}"
    resolution_ref = f"system:resolution:{incident['id']}"
    messages = [
        {"summary": "Synthetic two-vehicle collision report near Hussain Sagar; no injuries or blocked lanes asserted.", "confidence": 0.94, "evidence": [report_ref], "needs_review": True},
        {"summary": "No traffic-police verification token or authority evidence in this demo.", "confidence": 0, "evidence": [verification_ref], "needs_review": True},
        {"summary": "Traffic impact is unknown; no verified closure or live traffic feed is available.", "confidence": 0, "evidence": [route_ref], "needs_review": True},
        {"summary": "No route recommendation: this synthetic incident is unverified, so Google Routes did not run.", "routes": [], "evidence": [route_ref], "needs_review": True},
        {"summary": "Draft only: Incident reported near Hussain Sagar. Please follow on-site traffic-police directions.", "published": False, "channels": ["simulated"], "evidence": [report_ref], "needs_review": True},
        {"summary": "Incident remains open; no authorized resolution evidence supplied.", "resolved": False, "evidence": [resolution_ref], "needs_review": True},
    ]
    return messages[index]
