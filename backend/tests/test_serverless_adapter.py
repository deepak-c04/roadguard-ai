import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from backend import agents, integrations, store
from backend import main as api
from backend.models import PublicReport
from fastapi import HTTPException
from starlette.requests import Request


class ServerlessAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.old_db_path = store.DB_PATH
        store.DB_PATH = str(Path(self.tempdir.name) / "adapter.sqlite")
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        store.initialize()

    @staticmethod
    def demo_context():
        return {"incident": {**integrations.SYNTHETIC_DEMO_REPORT, "source": "synthetic_demo"}}

    def tearDown(self):
        store.DB_PATH = self.old_db_path
        self.env.stop()
        self.tempdir.cleanup()

    def test_local_without_secrets_keeps_sqlite_and_gateway_does_not_network(self):
        self.assertFalse(store.using_postgres())
        self.assertIsNone(store.get("missing"))
        post = AsyncMock(side_effect=AssertionError("network must not be called"))

        class Client:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, *args, **kwargs): return await post(*args, **kwargs)

        with patch.object(integrations.httpx, "AsyncClient", Client):
            with self.assertRaisesRegex(RuntimeError, "not confirmed"):
                asyncio.run(integrations.generate_gateway_text(instruction="test", context=self.demo_context()))
        post.assert_not_awaited()

    def test_vercel_requirements_keep_google_adk_out_of_serverless_runtime(self):
        root_requirements = Path(__file__).resolve().parents[2] / "requirements.txt"
        local_requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
        self.assertNotIn("google-adk", root_requirements.read_text(encoding="utf-8").lower())
        self.assertIn("google-adk", local_requirements.read_text(encoding="utf-8").lower())
        self.assertIn("firebase-admin", root_requirements.read_text(encoding="utf-8").lower())
        self.assertIn("firebase-admin", local_requirements.read_text(encoding="utf-8").lower())

    def test_hosted_status_does_not_claim_gemini_when_key_is_unused_by_runtime(self):
        with patch.dict(os.environ, {"VERCEL": "1"}), patch.object(integrations, "GEMINI_KEY", "configured-but-not-loaded"):
            status = integrations.service_status()
        self.assertFalse(status["gemini"])
        self.assertEqual(status["status"]["gemini"], "not_available_in_hosted_runtime")

    def test_scripted_hosted_demo_runs_without_ai_routes_or_dispatch(self):
        request = Request({"type": "http", "method": "POST", "path": "/api/demo/simulate", "headers": [],
                           "client": ("127.0.0.1", 1234), "server": ("test", 80), "scheme": "https", "query_string": b""})
        saved = {}
        with patch.dict(os.environ, {"VERCEL": "1", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}, clear=True), \
             patch("backend.agents.integrations.ai_gateway_ready", side_effect=AssertionError("AI readiness must not be queried")), \
             patch("backend.agents.integrations.local_ollama_enabled", side_effect=AssertionError("Ollama must not be queried")), \
             patch("backend.agents._gateway_specialist", new_callable=AsyncMock) as gateway, \
             patch("backend.agents._ollama_specialist", new_callable=AsyncMock) as ollama, \
             patch("backend.agents._adk_specialist", new_callable=AsyncMock) as adk, \
             patch("backend.agents.integrations.compute_routes", new_callable=AsyncMock) as routes, \
             patch("backend.main.integrations.persist_firestore", return_value="not_configured"), \
             patch("backend.main.store.consume_quota", return_value=True), \
             patch.object(store, "save", side_effect=lambda incident: saved.__setitem__(incident["id"], dict(incident))), \
             patch.object(store, "get", side_effect=lambda incident_id: saved.get(incident_id)), \
             patch.object(store, "all_incidents", return_value=[]):
            result = asyncio.run(api.simulate_demo(request))

        incident = result["incident"]
        handoffs = [step for step in incident["trace"] if step["kind"] == "specialist handoff"]
        self.assertEqual(incident["mode"], "synthetic_simulation")
        self.assertEqual(len(handoffs), 6)
        self.assertTrue(all(step["state"] == "simulated" for step in handoffs))
        self.assertEqual(incident["routes"], [])
        self.assertFalse(any(json.loads(step["output"]).get("published") is True for step in handoffs))
        self.assertIn("no model inference", " ".join(step["observation"].lower() for step in handoffs))
        self.assertTrue(any(step["kind"].startswith("review loop") and step["state"] == "blocked" for step in incident["trace"]))
        gateway.assert_not_awaited()
        ollama.assert_not_awaited()
        adk.assert_not_awaited()
        routes.assert_not_awaited()

    def test_local_status_exposes_gemini_when_configured(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(integrations, "GEMINI_KEY", "local-key-present"):
            status = integrations.service_status()
        self.assertTrue(status["gemini"])
        self.assertEqual(status["status"]["gemini"], "configured")

    def test_neon_migration_is_repeatable_and_uses_idempotent_ddl(self):
        migration = store.MIGRATION.read_text(encoding="utf-8")
        statements = [item.strip() for item in migration.split(";") if item.strip()]
        self.assertTrue(statements)
        self.assertTrue(all("CREATE TABLE IF NOT EXISTS" in item or "CREATE INDEX IF NOT EXISTS" in item for item in statements))
        connection = MagicMock()
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://fixture.invalid/roadguard"}), patch.object(store, "_postgres_connect", return_value=connection):
            store.initialize()
            store.initialize()
        calls = connection.__enter__.return_value.execute.call_args_list
        lock = ("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("roadguard:neon-schema",))
        self.assertEqual(calls[0].args, lock)
        self.assertEqual(calls[len(statements) + 1].args, lock)
        self.assertEqual(len(calls), (len(statements) + 1) * 2)

    def test_vercel_without_database_fails_closed_without_sqlite_fallback(self):
        db_path = Path(self.tempdir.name) / "must-not-exist.sqlite"
        store.DB_PATH = str(db_path)
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True):
            with self.assertRaisesRegex(store.StoreUnavailable, "SQLite fallback is disabled"):
                store.initialize()
        self.assertFalse(db_path.exists())

    def test_sqlite_global_and_caller_quotas_reset_by_window(self):
        self.assertTrue(store.consume_quota("demo", "client-a", limit=2, window_seconds=60, now=120))
        self.assertTrue(store.consume_quota("demo", "client-a", limit=2, window_seconds=60, now=121))
        self.assertFalse(store.consume_quota("demo", "client-a", limit=2, window_seconds=60, now=122))
        self.assertFalse(store.consume_quota("demo", "client-b", limit=2, window_seconds=60, now=123))
        self.assertTrue(store.consume_quota("demo", "client-a", limit=2, window_seconds=60, now=180))

    def test_neon_connection_error_does_not_fall_back_to_sqlite(self):
        db_path = Path(self.tempdir.name) / "must-not-write.sqlite"
        store.DB_PATH = str(db_path)
        incident = {"id": "RG-TEST", "created_at": "2026-12-08T00:00:00+00:00"}
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://fixture.invalid/roadguard"}), patch.object(store, "_postgres_connect", side_effect=store.StoreUnavailable("fixture unavailable")):
            with self.assertRaisesRegex(store.StoreUnavailable, "fixture unavailable"):
                store.save(incident)
        self.assertFalse(db_path.exists())

    def test_gateway_request_is_fixed_to_free_model_and_nvidia_with_bounded_output(self):
        observed = {}

        class Response:
            status_code = 200
            def json(self):
                return {"choices": [{"message": {"content": "x" * 5000}}]}

        class Client:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, url, *, json, headers):
                observed.update(url=url, body=json, headers=headers)
                return Response()

        env = {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-oidc-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}
        with patch.dict(os.environ, env), patch.object(integrations.httpx, "AsyncClient", Client):
            output = asyncio.run(integrations.generate_gateway_text(instruction="Only synthetic", context=self.demo_context()))
        self.assertEqual(len(output), 4000)
        self.assertEqual(observed["url"], integrations.VERCEL_GATEWAY_URL)
        self.assertEqual(observed["body"]["model"], "nvidia/nemotron-3.5-lightning-free")
        self.assertEqual(observed["body"]["providerOptions"]["gateway"]["only"], ["nvidia"])
        self.assertEqual(observed["body"]["max_tokens"], 512)
        self.assertLessEqual(len(observed["body"]["messages"][0]["content"]), integrations.MAX_GATEWAY_PROMPT_CHARS)
        self.assertEqual(observed["headers"]["Authorization"], "Bearer test-oidc-token")

    def test_request_scoped_vercel_oidc_header_enables_gateway_without_env_token(self):
        observed = {}

        class Response:
            status_code = 200
            def json(self):
                return {"choices": [{"message": {"content": "safe synthetic response"}}]}

        class Client:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, url, *, json, headers):
                observed.update(url=url, body=json, headers=headers)
                return Response()

        with patch.dict(os.environ, {"VERCEL": "1", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}, clear=True), \
                patch.object(integrations.httpx, "AsyncClient", Client):
            self.assertTrue(integrations.ai_gateway_ready(oidc_token="request-token"))
            output = asyncio.run(integrations.generate_gateway_text(
                instruction="Only synthetic", context=self.demo_context(), oidc_token="request-token"))
        self.assertEqual(output, "safe synthetic response")
        self.assertEqual(observed["headers"]["Authorization"], "Bearer request-token")
        self.assertNotIn("request-token", json.dumps(observed["body"]))

    def test_health_uses_request_scoped_oidc_without_returning_token(self):
        request = Request({"type": "http", "method": "GET", "path": "/api/health", "headers": [(b"x-vercel-oidc-token", b"health-token")], "client": ("127.0.0.1", 1234), "server": ("test", 80), "scheme": "https", "query_string": b""})
        with patch.dict(os.environ, {"VERCEL": "1", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}, clear=True):
            result = api.health(request)
        self.assertTrue(result["services"]["vercel_ai_gateway"])
        self.assertNotIn("health-token", json.dumps(result))

    def test_gateway_rejects_unbounded_prompt_and_unavailable_route_without_fallback(self):
        post = AsyncMock()

        class Client:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, *args, **kwargs): return await post(*args, **kwargs)

        env = {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-oidc-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}
        with patch.dict(os.environ, env), patch.object(integrations.httpx, "AsyncClient", Client), patch.object(integrations, "MAX_GATEWAY_PROMPT_CHARS", 80):
            with self.assertRaisesRegex(ValueError, "size limit"):
                asyncio.run(integrations.generate_gateway_text(instruction="test", context=self.demo_context()))
        post.assert_not_awaited()

        class FailedResponse:
            status_code = 503

        class FailedClient:
            def __init__(self, *args, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def post(self, *args, **kwargs): return FailedResponse()

        with patch.dict(os.environ, env), patch.object(integrations.httpx, "AsyncClient", FailedClient):
            with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                asyncio.run(integrations.generate_gateway_text(instruction="test", context=self.demo_context()))

    def test_gateway_rejects_public_incident_context_before_network(self):
        client_constructor = MagicMock()
        env = {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-oidc-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}
        with patch.dict(os.environ, env), patch.object(integrations.httpx, "AsyncClient", client_constructor):
            with self.assertRaisesRegex(RuntimeError, "only the built-in synthetic incident"):
                asyncio.run(integrations.generate_gateway_text(instruction="test", context={"incident": {"source": "public_report", "description": "private report"}}))
        client_constructor.assert_not_called()

    def test_hosted_gateway_is_never_used_for_public_incident_data(self):
        generate = AsyncMock(return_value={"summary": "must not be called"})
        incident = {
            "id": "RG-TEST", "title": "Synthetic test", "location": "Test junction", "description": "Synthetic fixture data only.",
            "lat": 17.4, "lng": 78.4, "source": "public_report", "verification": "unverified", "created_at": "2026-12-08T00:00:00+00:00",
        }
        with patch.dict(os.environ, {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}), \
                patch("backend.agents.integrations.ai_gateway_ready", return_value=True), \
                patch("backend.agents._gateway_specialist", generate), patch("backend.agents.store.save"), \
                patch("backend.agents.store.get", return_value=None):
            result = asyncio.run(agents.run_workflow(incident))
        generate.assert_not_awaited()
        self.assertEqual(result["mode"], "live_services_unavailable")
        self.assertTrue(all("never sent to the hosted Free AI route" in step["observation"] for step in result["trace"] if step["kind"] == "specialist handoff"))

    def test_synthetic_hosted_flow_uses_gateway_adapter_without_importing_adk_or_routes(self):
        async def gateway_response(_name, _instruction, context, *, oidc_token=None):
            return {"summary": "synthetic test result", "evidence": context["handoff"]["evidence"][:1], "needs_review": True}
        gateway = AsyncMock(side_effect=gateway_response)
        route = AsyncMock()
        adk = AsyncMock(side_effect=AssertionError("Vercel must not invoke local Google ADK"))
        incident = {
            "id": "RG-SAMPLE", "title": "Two-vehicle collision", "location": "Tank Bund Road", "description": "Synthetic demo report only.",
            "lat": 17.4239, "lng": 78.4738, "source": "synthetic_demo", "verification": "unverified", "created_at": "2026-12-08T00:00:00+00:00",
        }
        with patch.dict(os.environ, {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}), \
                patch("backend.agents.integrations.ai_gateway_ready", return_value=True), \
                patch("backend.agents._gateway_specialist", gateway), patch("backend.agents._adk_specialist", adk), \
                patch("backend.agents.integrations.compute_routes", route), patch("backend.agents.store.save"), \
                patch("backend.agents.store.get", return_value=None):
            result = asyncio.run(agents.run_workflow(incident, simulation=True))
        self.assertEqual(gateway.await_count, 6)
        adk.assert_not_awaited()
        route.assert_not_awaited()
        self.assertEqual(result["mode"], "live_ai_synthetic_demo")
        self.assertTrue(all(step["state"] == "done" for step in result["trace"] if step["kind"] == "specialist handoff"))

    def test_gateway_failure_stops_following_calls_without_model_fallback(self):
        gateway = AsyncMock(side_effect=RuntimeError("fixture route unavailable"))
        incident = {
            "id": "RG-SAMPLE", "title": "Two-vehicle collision", "location": "Tank Bund Road", "description": "Synthetic demo report only.",
            "lat": 17.4239, "lng": 78.4738, "source": "synthetic_demo", "verification": "unverified", "created_at": "2026-12-08T00:00:00+00:00",
        }
        with patch.dict(os.environ, {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-token", "ROADGUARD_AI_GATEWAY_FREE_ROUTE_CONFIRMED": "true"}), \
                patch("backend.agents.integrations.ai_gateway_ready", return_value=True), \
                patch("backend.agents._gateway_specialist", gateway), patch("backend.agents._adk_specialist", new_callable=AsyncMock) as adk, \
                patch("backend.agents.store.save"), patch("backend.agents.store.get", return_value=None):
            result = asyncio.run(agents.run_workflow(incident, simulation=True))
        gateway.assert_awaited_once()
        adk.assert_not_awaited()
        steps = [step for step in result["trace"] if step["kind"] == "specialist handoff"]
        self.assertEqual(len(steps), 6)
        self.assertTrue(all(step["state"] == "blocked" for step in steps))
        self.assertTrue(all("without fallback" in step["output"] or "not attempted" in step["observation"] for step in steps[1:]))

    def test_ai_gateway_confirmation_gate_fails_closed(self):
        env = {"VERCEL": "1", "VERCEL_OIDC_TOKEN": "test-token"}
        with patch.dict(os.environ, env, clear=True):
            self.assertFalse(integrations.ai_gateway_ready())

    def test_postgres_state_lock_uses_transaction_scoped_advisory_key_without_network(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        with patch.object(store, "using_postgres", return_value=True), patch.object(store, "_postgres_connect", return_value=connection):
            with store.incident_action_lock("RG-SYNTHETIC"):
                pass
        connection.execute.assert_called_once_with(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("incident:RG-SYNTHETIC",)
        )

    def test_hosted_report_intake_is_rejected_before_any_ai_or_database_write(self):
        request = Request({"type": "http", "method": "POST", "path": "/api/reports", "headers": [], "client": ("127.0.0.1", 1234), "server": ("test", 80), "scheme": "http", "query_string": b""})
        payload = PublicReport(title="Synthetic test", location="Test junction", description="Synthetic fixture report only.", lat=17.4, lng=78.4)
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True), patch.object(store, "save") as save, patch.object(agents, "run_workflow", new_callable=AsyncMock) as workflow:
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(api.submit_report(payload, request))
        self.assertEqual(raised.exception.status_code, 403)
        save.assert_not_called()
        workflow.assert_not_awaited()

    def test_request_burst_cap_returns_retry_after(self):
        request = Request({"type": "http", "method": "POST", "path": "/api/demo/run", "headers": [], "client": ("127.0.0.1", 1234), "server": ("test", 80), "scheme": "http", "query_string": b""})
        with patch("backend.main.time.time", return_value=180), patch("backend.store.time.time", return_value=180):
            api._consume_quota(request, "burst-test", limit=5, window_seconds=86400, burst_limit=2, burst_window_seconds=60)
            api._consume_quota(request, "burst-test", limit=5, window_seconds=86400, burst_limit=2, burst_window_seconds=60)
            with self.assertRaises(HTTPException) as raised:
                api._consume_quota(request, "burst-test", limit=5, window_seconds=86400, burst_limit=2, burst_window_seconds=60)
        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(raised.exception.headers["Retry-After"], "60")


if __name__ == "__main__":
    unittest.main(verbosity=2)
