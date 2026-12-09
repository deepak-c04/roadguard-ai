import asyncio
import json
import json as json_lib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import agents, integrations, store
from backend.main import app


class RoadGuardWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.local_provider_env = patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "false"})
        self.local_provider_env.start()
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "test.sqlite"
        store.DB_PATH = str(self.db_path)
        store.initialize()
        integrations.GEMINI_KEY = None
        integrations.MAPS_KEY = None
        integrations.ROUTES_KEY = None
        integrations._firebase_app = None
        integrations._firestore = None
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.tempdir.cleanup()
        self.local_provider_env.stop()

    def test_demo_workflow_has_six_specialists_and_a_persistence_tool_trace(self):
        response = self.client.post("/api/demo/run")
        self.assertEqual(response.status_code, 201)
        incident = response.json()["incident"]
        specialist_steps = [x for x in incident["trace"] if x["kind"] == "specialist handoff"]
        tools = [x for x in incident["trace"] if x["kind"].startswith("tool call")]
        self.assertEqual(len(specialist_steps), 6)
        self.assertEqual(len(tools), 1)  # SQLite persistence; no fake Routes call without a supplied destination.
        self.assertEqual(incident["mode"], "synthetic_demo")
        self.assertEqual(incident["routes"], [])
        self.assertTrue(any("before an authorized officer verifies" in x["observation"] for x in incident["trace"]))
        review = next(x for x in incident["trace"] if x["kind"].startswith("review loop"))
        self.assertFalse(json.loads(review["output"])["ready_for_human_review"])
        self.assertEqual(store.get(incident["id"])["id"], incident["id"])

    def test_opt_in_ollama_uses_one_local_inference_then_labeled_follow_ups(self):
        async def local_analyzer(name, instruction, context):
            self.assertEqual(name, "Accident Report Analyzer")
            return ({"summary": "Synthetic report notes two vehicles stopped near the curb.",
                     "confidence": 0.8, "evidence": context["handoff"]["evidence"][:1], "needs_review": True},
                    {"endpoint": "http://127.0.0.1:11434/api/chat", "model": "qwen3.5:9b",
                     "done": True, "inference_count": 1, "output_chars": 120})

        with patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}, clear=True), \
             patch("backend.agents._ollama_specialist", new=AsyncMock(side_effect=local_analyzer)) as ollama, \
             patch("backend.agents._gateway_specialist", new=AsyncMock()) as gateway, \
             patch("backend.agents._adk_specialist", new=AsyncMock()) as adk, \
             patch("backend.agents.integrations.compute_routes", new=AsyncMock()) as routes:
            response = self.client.post("/api/demo/run")

        self.assertEqual(response.status_code, 201)
        incident = response.json()["incident"]
        self.assertEqual(incident["mode"], "local_ai_synthetic_demo")
        steps = [step for step in incident["trace"] if step["kind"] == "specialist handoff"]
        self.assertEqual(len(steps), 6)
        self.assertEqual([step["state"] for step in steps], ["done", "simulated", "simulated", "simulated", "simulated", "simulated"])
        self.assertEqual(len([step for step in incident["trace"] if step["kind"] == "tool call · ollama.chat"]), 1)
        self.assertEqual(incident["routes"], [])
        review = next(step for step in incident["trace"] if step["kind"].startswith("review loop"))
        self.assertFalse(json.loads(review["output"])["ready_for_human_review"])
        ollama.assert_awaited_once()
        gateway.assert_not_awaited()
        adk.assert_not_awaited()
        routes.assert_not_awaited()

    def test_real_adapter_path_receives_fingerprint_and_sends_only_fixture_with_mocked_http(self):
        content_holder = {}

        def response_json():
            return {"model": "qwen3.5:9b", "done": True,
                    "message": {"content": content_holder["content"]}, "total_duration": 1}

        response = SimpleNamespace(status_code=200, json=response_json)
        with patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}, clear=True), \
             patch("backend.integrations.httpx.AsyncClient") as factory, \
             patch("backend.agents._gateway_specialist", new=AsyncMock()) as gateway, \
             patch("backend.agents._adk_specialist", new=AsyncMock()) as adk, \
             patch("backend.agents.integrations.compute_routes", new=AsyncMock()) as routes:
            client = factory.return_value.__aenter__.return_value

            async def mocked_post(url, *, json, headers):
                content_holder["content"] = json_lib.dumps({
                    "summary": "Synthetic report says two vehicles are stopped near the curb.",
                    "confidence": 0.8,
                    "evidence": json["format"]["properties"]["evidence"]["items"]["enum"][:1],
                    "needs_review": True,
                })
                return response

            client.post = AsyncMock(side_effect=mocked_post)
            result = self.client.post("/api/demo/run")

        self.assertEqual(result.status_code, 201)
        incident = result.json()["incident"]
        self.assertEqual(incident["mode"], "local_ai_synthetic_demo")
        call_step = next(step for step in incident["trace"] if step["kind"] == "tool call · ollama.chat")
        self.assertEqual(json.loads(call_step["output"])["inference_count"], 1)
        client.post.assert_awaited_once()
        body = client.post.call_args.kwargs["json"]
        prompt = body["messages"][1]["content"]
        self.assertIn("Synthetic demo report", prompt)
        self.assertNotIn(incident["report_fingerprint"], prompt)
        self.assertNotIn("report_fingerprint", prompt)
        self.assertEqual(incident["routes"], [])
        self.assertFalse(json.loads(next(step for step in incident["trace"] if step["kind"].startswith("review loop"))["output"])["ready_for_human_review"])
        gateway.assert_not_awaited()
        adk.assert_not_awaited()
        routes.assert_not_awaited()

    def test_local_ollama_failure_stops_without_retry_or_remote_fallback(self):
        with patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}, clear=True), \
             patch("backend.agents._ollama_specialist", new=AsyncMock(side_effect=TimeoutError("local timeout"))) as ollama, \
             patch("backend.agents._gateway_specialist", new=AsyncMock()) as gateway, \
             patch("backend.agents._adk_specialist", new=AsyncMock()) as adk, \
             patch("backend.agents.integrations.compute_routes", new=AsyncMock()) as routes:
            response = self.client.post("/api/demo/run")

        self.assertEqual(response.status_code, 201)
        incident = response.json()["incident"]
        self.assertEqual(incident["mode"], "local_ollama_failed")
        handoffs = [step for step in incident["trace"] if step["kind"] == "specialist handoff"]
        self.assertEqual(len(handoffs), 6)
        self.assertTrue(all(step["state"] == "blocked" for step in handoffs))
        self.assertEqual(len([step for step in incident["trace"] if step["kind"] == "tool call · ollama.chat"]), 1)
        failed_call = next(step for step in incident["trace"] if step["kind"] == "tool call · ollama.chat")
        self.assertTrue(json.loads(failed_call["input"])["tool_attempted"])
        self.assertNotIn("inference_count", json.loads(failed_call["input"]))
        self.assertEqual(incident["routes"], [])
        ollama.assert_awaited_once()
        gateway.assert_not_awaited()
        adk.assert_not_awaited()
        routes.assert_not_awaited()

    def test_public_report_never_uses_local_ollama_even_when_opted_in(self):
        with patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}, clear=True), \
             patch("backend.agents._ollama_specialist", new=AsyncMock()) as ollama:
            response = self.client.post("/api/reports", json={
                "title": "Synthetic local report", "location": "Synthetic test junction",
                "description": "Public form path test; not the bundled demo fixture.", "lat": 17.4, "lng": 78.4,
            })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["incident"]["mode"], "live_services_unavailable")
        ollama.assert_not_awaited()

    def test_demo_approval_is_recorded_but_never_published(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        response = self.client.post(f"/api/incidents/{incident['id']}/approve-alerts", json={"approved": True})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["published"])
        self.assertEqual(response.json()["channels"], "simulation_only")
        self.assertEqual(response.json()["incident"]["external_dispatch"], "not_configured")

    def test_authority_verification_fails_closed_without_firebase(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        no_token = self.client.post(f"/api/incidents/{incident['id']}/verify", json={})
        self.assertEqual(no_token.status_code, 401)
        with_token = self.client.post(f"/api/incidents/{incident['id']}/verify", headers={"Authorization": "Bearer not-a-token"})
        self.assertEqual(with_token.status_code, 503)

    def test_operator_login_is_disabled_without_server_firebase_configuration(self):
        response = self.client.post("/api/auth/login", json={"email": "operator@example.test", "password": "synthetic-password"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.json()["detail"])

    def test_operator_login_returns_only_short_lived_id_token(self):
        with patch("backend.main.integrations.service_status", return_value={"firebase_auth_login": True}), \
             patch("backend.main.integrations.firebase_sign_in", new=AsyncMock(return_value={"id_token": "test-id-token", "uid": "officer-1", "expires_in": 1800})) as login:
            response = self.client.post("/api/auth/login", json={"email": "operator@example.test", "password": "synthetic-password"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"id_token": "test-id-token", "expires_in": 1800})
        login.assert_awaited_once_with("operator@example.test", "synthetic-password")

    def test_operator_login_returns_generic_invalid_credential_error(self):
        with patch("backend.main.integrations.service_status", return_value={"firebase_auth_login": True}), \
             patch("backend.main.integrations.firebase_sign_in", new=AsyncMock(side_effect=integrations.FirebaseLoginError("invalid_credentials"))):
            response = self.client.post("/api/auth/login", json={"email": "operator@example.test", "password": "wrong"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Email or password could not be verified")

    def test_alert_approver_cannot_verify_incident(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        with patch("backend.main.integrations.verify_firebase_token", return_value={"uid": "approver-1", "alert_approver": True}):
            response = self.client.post(f"/api/incidents/{incident['id']}/verify", headers={"Authorization": "Bearer valid-shaped-token"})
        self.assertEqual(response.status_code, 403)

    def test_alert_approver_cannot_reject_incident(self):
        incident = self.client.post("/api/reports", json={
            "title": "Synthetic collision", "location": "Test junction", "description": "Synthetic report for rejection authorization coverage.",
            "lat": 17.4, "lng": 78.4,
        }).json()["incident"]
        with patch("backend.main.integrations.verify_firebase_token", return_value={"uid": "approver-1", "alert_approver": True}):
            response = self.client.post(f"/api/incidents/{incident['id']}/reject", json={"rejection_note": "Insufficient evidence after review."}, headers={"Authorization": "Bearer valid-shaped-token"})
        self.assertEqual(response.status_code, 403)

    def test_authorized_police_rejection_is_audited_and_idempotent(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        incident.update({"verification": "verified", "location_verified": True, "routes": [{"source": "test route"}],
                         "route_version": 1, "alert_state": "approved_simulated", "approved_by": "old-approval"})
        store.save(incident)
        headers = {"Authorization": "Bearer synthetic-test-token"}
        payload = {"rejection_note": "Police review found insufficient evidence."}
        with patch("backend.main._authority", return_value={"uid": "officer-1"}):
            response = self.client.post(f"/api/incidents/{incident['id']}/reject", json=payload, headers=headers)
            replay = self.client.post(f"/api/incidents/{incident['id']}/reject", json=payload, headers=headers)
            verify = self.client.post(f"/api/incidents/{incident['id']}/verify", json={}, headers=headers)
            resolve = self.client.post(f"/api/incidents/{incident['id']}/resolve", json={"resolution_note": "Rejected report closed."}, headers=headers)
        self.assertEqual(response.status_code, 200)
        rejected = response.json()["incident"]
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["verification"], "rejected")
        self.assertEqual(rejected["routes"], [])
        self.assertEqual(rejected["alert_state"], "draft")
        self.assertNotIn("approved_by", rejected)
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()["replayed"])
        self.assertEqual(verify.status_code, 409)
        self.assertEqual(resolve.status_code, 409)

    def test_unverified_report_never_calls_google_routes_even_with_destination(self):
        route_tool = AsyncMock(return_value={"status": "live", "routes": [{"polyline": "real"}]})
        with patch("backend.agents.integrations.compute_routes", route_tool):
            response = self.client.post("/api/reports", json={
                "title": "Synthetic collision", "location": "Test junction", "description": "Synthetic test report with route destination.",
                "lat": 17.4, "lng": 78.4, "destination_lat": 17.5, "destination_lng": 78.5,
            })
        self.assertEqual(response.status_code, 201)
        route_tool.assert_not_awaited()
        incident = response.json()["incident"]
        self.assertEqual(incident["routes"], [])
        self.assertTrue(any(x["kind"] == "route authorization gate" for x in incident["trace"]))

    def test_verified_report_may_request_real_routes_for_supplied_destination(self):
        incident = self.client.post("/api/reports", json={
            "title": "Synthetic collision", "location": "Test junction", "description": "Synthetic test report with route destination.",
            "lat": 17.4, "lng": 78.4, "destination_lat": 17.5, "destination_lng": 78.5,
        }).json()["incident"]
        route_tool = AsyncMock(return_value={"status": "live", "routes": [{"polyline": "test-encoded-route", "source": "Google Routes API"}]})
        with patch("backend.main._authority", return_value={"uid": "officer-1"}), patch("backend.agents.integrations.compute_routes", route_tool):
            response = self.client.post(f"/api/incidents/{incident['id']}/verify", json={"confirm_reported_pin": True}, headers={"Authorization": "Bearer synthetic-test-token"})
        self.assertEqual(response.status_code, 200)
        route_tool.assert_awaited_once()
        verified = response.json()["incident"]
        self.assertEqual(verified["verification"], "verified")
        self.assertEqual(verified["routes"][0]["source"], "Google Routes API")
        self.assertTrue(any(source["source"] == "google_routes_api" for source in verified["evidence_provenance"]))

    def test_static_map_proxy_fails_closed_without_maps_key(self):
        response = self.client.get("/api/map/static?lat=17.4&lng=78.4")
        self.assertEqual(response.status_code, 503)

    def test_built_frontend_is_served_by_backend_and_spa_fallback(self):
        from pathlib import Path
        from backend.main import FRONTEND_DIST
        if not (Path(FRONTEND_DIST) / "index.html").is_file():
            self.skipTest("Build frontend first with npm run build")
        root = self.client.get("/")
        deep_link = self.client.get("/operator/incidents")
        self.assertEqual(root.status_code, 200)
        self.assertIn('id="root"', root.text)
        self.assertIn("no-store", root.headers.get("cache-control", ""))
        self.assertEqual(deep_link.status_code, 200)
        self.assertIn('id="root"', deep_link.text)
        self.assertIn("no-store", deep_link.headers.get("cache-control", ""))

    def test_route_tool_requires_explicit_destination_and_real_key(self):
        result = asyncio.run(integrations.compute_routes((17.4, 78.4), (17.5, 78.5)))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["routes"], [])
        self.assertIn("not configured", result["reason"])

    def test_routes_demo_key_enables_routes_without_static_maps(self):
        calls = []
        class Response:
            status_code = 200
            def json(self):
                return {"routes": [{"duration": "500s", "distanceMeters": 3200,
                                    "polyline": {"encodedPolyline": "synthetic-polyline"}}]}
        class Client:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, url, *, json, headers):
                calls.append((url, json, dict(headers)))
                return Response()

        with patch.object(integrations, "ROUTES_KEY", "fixture-demo-key"), \
                patch.object(integrations, "MAPS_KEY", None), \
                patch.object(integrations.httpx, "AsyncClient", Client):
            result = asyncio.run(integrations.compute_routes((17.4, 78.4), (17.5, 78.5)))
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                asyncio.run(integrations.fetch_static_map(17.4, 78.4))

        self.assertEqual(result["status"], "live")
        self.assertEqual(result["routes"][0]["source"], "Google Routes API")
        self.assertEqual(calls[0][2]["X-Goog-Api-Key"], "fixture-demo-key")

    def test_service_status_distinguishes_routes_key_from_static_map_key(self):
        with patch.object(integrations, "ROUTES_KEY", "fixture-demo-key"), \
                patch.object(integrations, "MAPS_KEY", None), \
                patch.object(integrations, "ai_gateway_ready", return_value=False):
            status = integrations.service_status()
        self.assertTrue(status["routes"])
        self.assertEqual(status["status"]["routes"], "configured_call_unverified")
        self.assertFalse(status["maps"])

    def test_partial_destination_is_rejected(self):
        response = self.client.post("/api/reports", json={
            "title": "Synthetic crash", "location": "Synthetic road", "description": "This is a synthetic test report.",
            "lat": 17.4, "lng": 78.4, "destination_lat": 17.5,
        })
        self.assertEqual(response.status_code, 422)

    def test_public_report_records_unavailable_ai_instead_of_mock_output(self):
        response = self.client.post("/api/reports", json={
            "title": "Synthetic crash", "location": "Synthetic road", "description": "This is a synthetic test report.",
            "lat": 17.4, "lng": 78.4,
        })
        self.assertEqual(response.status_code, 201)
        incident = response.json()["incident"]
        self.assertEqual(incident["mode"], "live_services_unavailable")
        self.assertTrue(all(step["state"] == "blocked" for step in incident["trace"] if step["kind"] == "specialist handoff"))
        self.assertTrue(all("not configured" in step["output"] for step in incident["trace"] if step["kind"] == "specialist handoff"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
