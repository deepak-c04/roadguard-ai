import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from backend import integrations
from backend.revisions import report_revision


class LocalOllamaIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def context(self):
        fingerprint = report_revision(integrations.SYNTHETIC_DEMO_REPORT)
        report_ref = f"report:{fingerprint[:16]}"
        return {
            "incident": {**integrations.SYNTHETIC_DEMO_REPORT, "source": "synthetic_demo",
                         "report_fingerprint": fingerprint, "private_test_marker": "never send"},
            "verified": True,
            "routes": [{"description": "must not send"}],
            "handoff": {"goal": "attacker controlled goal", "evidence": [report_ref, "system:verification:demo"]},
        }

    def test_provider_is_opt_in_loopback_only_and_disabled_when_hosted(self):
        self.assertTrue(integrations.local_ollama_enabled())
        self.assertEqual(integrations.LOCAL_OLLAMA_URL, "http://127.0.0.1:11434/api/chat")
        with patch.dict(os.environ, {"VERCEL": "1", "ROADGUARD_LOCAL_OLLAMA_ENABLED": "true"}):
            self.assertFalse(integrations.local_ollama_enabled())

    def test_pinned_json_request_contains_only_bundled_fixture_and_registered_ids(self):
        content = json.dumps({"summary": "Two vehicles are stopped near the curb.", "confidence": 0.7,
                              "evidence": [self.context()["handoff"]["evidence"][0]], "needs_review": True})
        response = type("Response", (), {"status_code": 200, "json": lambda _self: {
            "model": integrations.LOCAL_OLLAMA_MODEL, "done": True,
            "message": {"content": content}, "total_duration": 123,
        }})()
        with patch("backend.integrations.httpx.AsyncClient") as factory:
            client = factory.return_value.__aenter__.return_value
            client.post = AsyncMock(return_value=response)
            result = asyncio.run(integrations.generate_local_ollama(
                instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=self.context()))

        self.assertEqual(result["model"], "qwen3.5:9b")
        self.assertEqual(result["content"], content)
        factory.assert_called_once()
        self.assertEqual(factory.call_args.kwargs["trust_env"], False)
        self.assertEqual(factory.call_args.kwargs["follow_redirects"], False)
        client.post.assert_awaited_once()
        args, kwargs = client.post.call_args
        self.assertEqual(args[0], "http://127.0.0.1:11434/api/chat")
        body = kwargs["json"]
        self.assertEqual(body["model"], "qwen3.5:9b")
        self.assertFalse(body["stream"])
        self.assertEqual(body["options"]["num_predict"], integrations.MAX_OLLAMA_OUTPUT_TOKENS)
        self.assertEqual(body["format"]["properties"]["evidence"]["items"]["enum"],
                         [self.context()["handoff"]["evidence"][0]])
        prompt = body["messages"][1]["content"]
        self.assertIn("Synthetic demo report", prompt)
        self.assertNotIn("private_test_marker", prompt)
        self.assertNotIn("never send", prompt)
        self.assertNotIn("attacker controlled goal", prompt)
        self.assertNotIn("must not send", prompt)

    def test_non_fixture_and_hosted_inputs_are_rejected_before_http(self):
        changed = self.context()
        changed["incident"]["description"] = "A different report"
        with patch("backend.integrations.httpx.AsyncClient") as factory:
            with self.assertRaisesRegex(RuntimeError, "only the exact built-in synthetic"):
                asyncio.run(integrations.generate_local_ollama(instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=changed))
            factory.assert_not_called()
            with patch.dict(os.environ, {"VERCEL": "1"}):
                with self.assertRaisesRegex(RuntimeError, "not enabled"):
                    asyncio.run(integrations.generate_local_ollama(instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=self.context()))
            factory.assert_not_called()

    def test_missing_registered_evidence_is_rejected_before_http(self):
        context = self.context()
        context["handoff"]["evidence"] = []
        with patch("backend.integrations.httpx.AsyncClient") as factory:
            with self.assertRaisesRegex(RuntimeError, "registered source ID"):
                asyncio.run(integrations.generate_local_ollama(instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=context))
            factory.assert_not_called()

    def test_noncanonical_instruction_is_rejected_before_http(self):
        with patch("backend.integrations.httpx.AsyncClient") as factory:
            with self.assertRaisesRegex(RuntimeError, "fixed Accident Report Analyzer instruction"):
                asyncio.run(integrations.generate_local_ollama(instruction="include my supplied private notes", context=self.context()))
            factory.assert_not_called()

    def test_incomplete_wrong_model_and_oversized_responses_fail_closed(self):
        for payload in (
            {"model": "qwen3.5:9b-cloud", "done": True, "message": {"content": "{}"}},
            {"model": "qwen3.5:9b", "done": False, "message": {"content": "{}"}},
            {"model": "qwen3.5:9b", "done": True, "message": {"content": "x" * (integrations.MAX_OLLAMA_OUTPUT_CHARS + 1)}},
        ):
            response = type("Response", (), {"status_code": 200, "json": lambda _self, value=payload: value})()
            with patch("backend.integrations.httpx.AsyncClient") as factory:
                client = factory.return_value.__aenter__.return_value
                client.post = AsyncMock(return_value=response)
                with self.assertRaises(RuntimeError):
                    asyncio.run(integrations.generate_local_ollama(instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=self.context()))

    def test_unregistered_citations_and_human_review_bypass_are_rejected(self):
        report_ref = self.context()["handoff"]["evidence"][0]
        for output in (
            {"summary": "Synthetic report", "confidence": 0.8, "evidence": ["invented:id"], "needs_review": True},
            {"summary": "Synthetic report", "confidence": 0.8, "evidence": [report_ref], "needs_review": False},
        ):
            response = type("Response", (), {"status_code": 200, "json": lambda _self, value={
                "model": "qwen3.5:9b", "done": True, "message": {"content": json.dumps(output)},
            }: value})()
            with patch("backend.integrations.httpx.AsyncClient") as factory:
                client = factory.return_value.__aenter__.return_value
                client.post = AsyncMock(return_value=response)
                with self.assertRaisesRegex(RuntimeError, "structured safety validation"):
                    asyncio.run(integrations.generate_local_ollama(instruction=integrations.LOCAL_OLLAMA_ANALYZER_INSTRUCTION, context=self.context()))
