"""Synthetic-only adversarial scenarios for incident safety gates."""
import asyncio
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import agents, integrations, store
from backend import main as api
from backend.main import app


class AdversarialScenarioTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        store.DB_PATH = str(Path(self.tempdir.name) / "adversarial.sqlite")
        store.initialize()
        integrations.GEMINI_KEY = None
        integrations.MAPS_KEY = None
        integrations._firebase_app = None
        integrations._firestore = None
        os.environ.pop("VERCEL", None)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.tempdir.cleanup()

    @staticmethod
    def report(**overrides):
        payload = {
            "title": "Synthetic collision", "location": "Test junction, north entrance",
            "description": "Synthetic fixture report for safety regression tests.",
            "lat": 17.4, "lng": 78.4, "destination_lat": 17.5, "destination_lng": 78.5,
        }
        payload.update(overrides)
        return payload

    def test_conflicting_reports_remain_separate_unverified_claims(self):
        first = self.client.post("/api/reports", json=self.report(description="Synthetic report says one lane is blocked."))
        second = self.client.post("/api/reports", json=self.report(description="Synthetic report says no lane is blocked."))
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        a, b = first.json()["incident"], second.json()["incident"]
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual((a["verification"], b["verification"]), ("unverified", "unverified"))
        self.assertEqual(a["evidence_provenance"][0]["trust"], "unverified_claim")
        self.assertEqual(a["routes"], [])
        review = next(step for step in a["trace"] if step["kind"].startswith("review loop"))
        self.assertFalse(json.loads(review["output"])["ready_for_human_review"])
        self.assertIn("Traffic-police verification required", review["observation"])

    def test_missing_and_ambiguous_location_fail_closed_for_routes(self):
        missing = self.report()
        missing.pop("lat")
        response = self.client.post("/api/reports", json=missing)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(store.all_incidents(), [])

        report = self.client.post("/api/reports", json=self.report(location="Somewhere near Main Street")).json()["incident"]
        route = AsyncMock(return_value={"status": "live", "routes": [{"description": "fabricated test route"}]})
        with patch("backend.main._authority", return_value={"uid": "officer-test"}), patch("backend.agents.integrations.compute_routes", route):
            verified = self.client.post(f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": False}, headers={"Authorization": "Bearer test"})
        self.assertEqual(verified.status_code, 200)
        route.assert_not_awaited()
        self.assertEqual(verified.json()["incident"]["routes"], [])
        gate = next(step for step in verified.json()["incident"]["trace"] if step["kind"] == "route location-confirmation gate")
        self.assertEqual(gate["state"], "blocked")
        self.assertIn("not confirmed by traffic police", gate["observation"])

    def test_exact_duplicate_is_not_counted_as_independent_evidence_or_reprocessed(self):
        payload = self.report()
        first = self.client.post("/api/reports", json=payload)
        second = self.client.post("/api/reports", json=payload)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["duplicate"])
        incident = second.json()["incident"]
        self.assertEqual(incident["id"], first.json()["incident"]["id"])
        self.assertEqual(incident["duplicate_report_count"], 1)
        self.assertEqual(len([step for step in incident["trace"] if step["kind"] == "specialist handoff"]), 6)
        duplicate_gate = next(step for step in incident["trace"] if step["kind"] == "duplicate intake gate")
        self.assertEqual(duplicate_gate["state"], "blocked")
        self.assertIn("not counted as independent corroboration", duplicate_gate["observation"])
        self.assertEqual(len(store.all_incidents()), 1)

    def test_concurrent_exact_report_posts_create_one_incident(self):
        payload = self.report()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.client.post("/api/reports", json=payload), range(2)))
        self.assertCountEqual([response.status_code for response in responses], [200, 201])
        incidents = [response.json()["incident"] for response in responses]
        self.assertEqual(incidents[0]["id"], incidents[1]["id"])
        self.assertEqual(len(store.all_incidents()), 1)
        self.assertEqual(store.all_incidents()[0]["duplicate_report_count"], 1)

    def test_duplicate_receipt_survives_the_original_workflow_save(self):
        payload = self.report()
        duplicate_once = True

        async def interleaved_workflow(incident, simulation=False):
            nonlocal duplicate_once
            if duplicate_once:
                duplicate_once = False
                duplicate = await api._create_report(api.PublicReport(**payload))
                self.assertTrue(duplicate["duplicate_submission"])
            return incident

        with patch("backend.main.agents.run_workflow", side_effect=interleaved_workflow):
            response = self.client.post("/api/reports", json=payload)
        self.assertEqual(response.status_code, 201)
        incident = store.get(response.json()["incident"]["id"])
        self.assertEqual(incident["duplicate_report_count"], 1)
        self.assertTrue(any(step["kind"] == "duplicate intake gate" for step in incident["trace"]))

    def test_concurrent_exact_verifications_start_only_one_route_workflow(self):
        report = self.client.post("/api/reports", json=self.report()).json()["incident"]

        async def routes(*_args):
            await asyncio.sleep(0.05)
            return {"status": "live", "routes": [{"description": "synthetic mocked route"}]}

        with patch("backend.main._authority", return_value={"uid": "officer-test"}), patch("backend.agents.integrations.compute_routes", AsyncMock(side_effect=routes)) as route:
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _: self.client.post(
                    f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": True},
                    headers={"Authorization": "Bearer test"}), range(2)))
            replay = self.client.post(f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": True}, headers={"Authorization": "Bearer test"})
        self.assertCountEqual([response.status_code for response in responses], [200, 409])
        route.assert_awaited_once()
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()["replayed"])
        route.assert_awaited_once()
        final = store.get(report["id"])
        self.assertEqual(final["route_version"], 1)
        self.assertTrue(final["location_verified"])

    def test_older_route_response_version_is_discarded(self):
        report = self.client.post("/api/reports", json=self.report()).json()["incident"]
        old_route = AsyncMock(return_value={"status": "live", "route_version": 0, "request_id": "older-request",
                                            "routes": [{"description": "outdated synthetic route"}]})
        with patch("backend.main._authority", return_value={"uid": "officer-test"}), patch("backend.agents.integrations.compute_routes", old_route):
            response = self.client.post(f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": True}, headers={"Authorization": "Bearer test"})
        self.assertEqual(response.status_code, 200)
        incident = response.json()["incident"]
        self.assertEqual(incident["route_version"], 1)
        self.assertEqual(incident["routes"], [])
        trace = next(step for step in incident["trace"] if step["kind"] == "tool call · google_routes.computeRoutes")
        self.assertEqual(trace["state"], "blocked")
        self.assertIn("version/request ID mismatch", trace["observation"])

    def test_stale_routes_response_is_discarded_and_route_agent_blocked(self):
        report = self.client.post("/api/reports", json=self.report()).json()["incident"]
        stale_routes = [{"description": "stale synthetic route", "source": "old cache"}]
        route = AsyncMock(return_value={"status": "stale", "reason": "timestamp exceeds freshness window", "routes": stale_routes})
        with patch("backend.main._authority", return_value={"uid": "officer-test"}), patch("backend.agents.integrations.compute_routes", route):
            result = self.client.post(f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": True}, headers={"Authorization": "Bearer test"})
        self.assertEqual(result.status_code, 200)
        route.assert_awaited_once()
        incident = result.json()["incident"]
        self.assertEqual(incident["routes"], [])
        route_step = next(step for step in incident["trace"] if step["kind"] == "tool call · google_routes.computeRoutes")
        self.assertEqual(route_step["state"], "blocked")
        self.assertIn("No route recommendation accepted", route_step["observation"])

    def test_unavailable_routes_response_cannot_smuggle_route_payload(self):
        report = self.client.post("/api/reports", json=self.report()).json()["incident"]
        route = AsyncMock(return_value={"status": "unavailable", "reason": "API key not configured", "routes": [{"description": "must be discarded"}]})
        with patch("backend.main._authority", return_value={"uid": "officer-test"}), patch("backend.agents.integrations.compute_routes", route):
            result = self.client.post(f"/api/incidents/{report['id']}/verify", json={"confirm_reported_pin": True}, headers={"Authorization": "Bearer test"})
        self.assertEqual(result.status_code, 200)
        route.assert_awaited_once()
        incident = result.json()["incident"]
        self.assertEqual(incident["routes"], [])
        route_step = next(step for step in incident["trace"] if step["kind"] == "tool call · google_routes.computeRoutes")
        self.assertEqual(route_step["state"], "blocked")
        self.assertEqual(json.loads(route_step["output"])["routes"], [])

    def test_specialist_timeout_stops_downstream_model_and_route_calls(self):
        integrations.GEMINI_KEY = "test-key"
        model = AsyncMock(side_effect=TimeoutError())
        route = AsyncMock(return_value={"status": "live", "routes": [{"description": "must not be reached"}]})
        with patch("backend.agents._adk_specialist", model), patch("backend.agents.integrations.compute_routes", route), patch("backend.agents.store.save"):
            incident = {
                "id": "RG-TIMEOUT", "title": "Synthetic collision", "location": "Test junction", "description": "Synthetic timeout fixture.",
                "lat": 17.4, "lng": 78.4, "destination_lat": 17.5, "destination_lng": 78.5,
                "source": "public_report", "verification": "verified", "location_verified": True,
                "evidence_provenance": [{"id": "report:timeout", "source": "public_report", "trust": "unverified_claim"}],
            }
            result = asyncio.run(agents.run_workflow(incident))
        model.assert_awaited_once()
        route.assert_not_awaited()
        blocked = [step for step in result["trace"] if step["state"] == "blocked"]
        self.assertTrue(any(step["agent"] == "Accident Report Analyzer" and "timed out" in step["observation"] for step in blocked))
        self.assertTrue(any(step["agent"] == "Alternative Route Planner" and "blocked after" in step["observation"] for step in blocked))
        review = next(step for step in result["trace"] if step["kind"].startswith("review loop"))
        self.assertFalse(json.loads(review["output"])["ready_for_human_review"])

    def test_unknown_evidence_source_blocks_decision_and_downstream_work(self):
        integrations.GEMINI_KEY = "test-key"
        model = AsyncMock(return_value={"summary": "unsupported claim", "evidence": ["spoof:source"], "needs_review": False})
        with patch("backend.agents._adk_specialist", model), patch("backend.agents.store.save"):
            response = self.client.post("/api/reports", json=self.report())
        self.assertEqual(response.status_code, 201)
        incident = response.json()["incident"]
        model.assert_awaited_once()
        analyzer = next(step for step in incident["trace"] if step["agent"] == "Accident Report Analyzer" and step["kind"] == "specialist handoff")
        self.assertEqual(analyzer["state"], "blocked")
        self.assertIn("source IDs", analyzer["observation"])
        self.assertIn("spoof:source", analyzer["output"])
        self.assertEqual(incident["routes"], [])
        review = next(step for step in incident["trace"] if step["kind"].startswith("review loop"))
        self.assertIn("cited evidence outside", json.loads(review["output"])["blocked_reason"])

    def test_alert_approval_cannot_bypass_verification_or_failed_review(self):
        incident = self.client.post("/api/reports", json=self.report()).json()["incident"]
        path = f"/api/incidents/{incident['id']}/approve-alerts"
        with patch("backend.main._authority", return_value={"uid": "approver", "alert_approver": True}):
            unverified = self.client.post(path, json={"approved": True}, headers={"Authorization": "Bearer test"})
        self.assertEqual(unverified.status_code, 409)
        self.assertIn("verification is required", unverified.json()["detail"])

        stored = store.get(incident["id"])
        stored["verification"] = "verified"
        stored["trace"].append({"id": "review", "agent": "Human Safety Review Loop", "kind": "review loop · pass 1/1",
                                "input": "test", "output": json.dumps({"ready_for_human_review": False}), "observation": "blocked", "state": "blocked"})
        store.save(stored)
        with patch("backend.main._authority", return_value={"uid": "approver", "alert_approver": True}):
            failed_review = self.client.post(path, json={"approved": True}, headers={"Authorization": "Bearer test"})
        self.assertEqual(failed_review.status_code, 409)
        self.assertIn("safety review is absent or failed", failed_review.json()["detail"])
        self.assertNotEqual(store.get(incident["id"]).get("alert_state"), "approved_simulated")

    def test_concurrent_approval_replays_one_simulated_decision(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        path = f"/api/incidents/{incident['id']}/approve-alerts"
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.client.post(path, json={"approved": True}), range(2)))
        self.assertEqual([response.status_code for response in responses], [200, 200])
        self.assertCountEqual([response.json()["replayed"] for response in responses], [False, True])
        self.assertEqual(len({response.json()["incident"]["alert_approved_at"] for response in responses}), 1)
        self.assertTrue(all(response.json()["published"] is False for response in responses))
        self.assertEqual(store.get(incident["id"])["external_dispatch"], "not_configured")

    def test_repeated_resolution_is_idempotent_and_conflicting_replay_is_blocked(self):
        incident = self.client.post("/api/demo/run").json()["incident"]
        path = f"/api/incidents/{incident['id']}/resolve"
        note = "Synthetic incident resolved for the demo."
        first = self.client.post(path, json={"resolution_note": note})
        replay = self.client.post(path, json={"resolution_note": note})
        conflict = self.client.post(path, json={"resolution_note": "Different synthetic resolution note."})
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()["replayed"])
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()["replayed"])
        self.assertEqual(first.json()["incident"]["resolved_at"], replay.json()["incident"]["resolved_at"])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(store.get(incident["id"])["resolution_note"], note)


if __name__ == "__main__":
    unittest.main(verbosity=2)
