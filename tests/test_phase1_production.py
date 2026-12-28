"""Focused Phase 1 production-foundation tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from marketing_crew.brief import load_brief, to_brief_model, to_crew_inputs
from marketing_crew.config import AppConfig
from marketing_crew.errors import MarketingCrewError, ProviderError, ProviderUnavailableError, with_retry
from marketing_crew.logging_utils import redact_secrets
from marketing_crew.providers.base import LLMProvider
from marketing_crew.providers.groq_provider import GroqLiteLLMProvider
from marketing_crew.providers.storage_provider import LocalFilesystemStorageProvider
from marketing_crew.runner import run_workflow

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_PLACEHOLDER_KEYS = {
    "brand",
    "brand_name",
    "brand_description",
    "product_category",
    "audience",
    "goal",
    "brand_voice",
    "content_pillars",
    "platforms",
    "campaign_duration",
    "verified_facts",
}


class StubLLMProvider(LLMProvider):
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, float]] = []

    def generate(self, prompt: str, *, system_prompt: str = "", timeout_seconds: float = 30.0) -> str:
        self.calls.append((prompt, timeout_seconds))
        return self.responses.pop(0)


class Phase1ProductionTests(unittest.TestCase):
    def test_all_11_crew_placeholders_and_stable_project_id_preserved(self) -> None:
        brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")
        inputs = to_crew_inputs(brief)
        self.assertEqual(set(inputs.keys()), EXPECTED_PLACEHOLDER_KEYS)

        m1 = to_brief_model(brief)
        m2 = to_brief_model(brief)
        self.assertEqual(m1.project_id, m2.project_id)
        self.assertTrue(m1.project_id.startswith("proj_"))

    def test_runner_supports_llm_provider_di_and_persists_run_record(self) -> None:
        strategy_md = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        calendar_md = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")
        llm = StubLLMProvider([strategy_md, calendar_md])
        cfg = AppConfig.from_env({"APP_ENV": "test", "PROVIDER_TIMEOUT_SECONDS": "12"})

        with tempfile.TemporaryDirectory() as tmp:
            store = LocalFilesystemStorageProvider(tmp)
            result = run_workflow(
                REPO_ROOT / "briefs" / "motogear.json",
                llm_provider=llm,
                storage_provider=store,
                config=cfg,
            )

            self.assertEqual(len(llm.calls), 2)
            self.assertEqual(llm.calls[0][1], 12.0)
            self.assertIn(strategy_md, llm.calls[1][0])
            self.assertEqual(result["run_record"].status, "completed")
            self.assertTrue(result["run_id"].startswith("run_"))
            self.assertTrue((Path(tmp) / "run_record.json").exists())
            self.assertEqual(result["evaluation"]["status"], "DRAFT_REQUIRES_VERIFICATION")

    def test_runner_requires_runner_or_llm_provider(self) -> None:
        with self.assertRaises(MarketingCrewError):
            run_workflow(REPO_ROOT / "briefs" / "motogear.json")

    def test_runner_redacts_secrets_on_failure(self) -> None:
        def failing_strategy(_: dict[str, str]) -> str:
            raise RuntimeError("Bad key gsk_secretvalue123456")

        with self.assertRaises(RuntimeError):
            run_workflow(
                REPO_ROOT / "briefs" / "motogear.json",
                strategy_runner=failing_strategy,
                calendar_runner=lambda _, __: "",
            )
        self.assertEqual(redact_secrets("Bad key gsk_secretvalue123456"), "Bad key [REDACTED_SECRET]")

    def test_groq_provider_passes_timeout_and_retries_bounded(self) -> None:
        cfg = AppConfig.from_env({"APP_ENV": "test", "GROQ_API_KEY": "gsk_dummy123456", "PROVIDER_MAX_RETRIES": "1", "PROVIDER_TIMEOUT_SECONDS": "9"})
        provider = GroqLiteLLMProvider(cfg)

        calls = {"n": 0}

        def fake_completion(**kwargs):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            self.assertEqual(kwargs["timeout"], 9.0)
            self.assertEqual(kwargs["model"], "groq/openai/gpt-oss-120b")
            if calls["n"] == 1:
                raise TimeoutError("transient timeout")
            return {"choices": [{"message": {"content": "ok"}}]}

        with patch("litellm.completion", side_effect=fake_completion):
            self.assertEqual(provider.generate("hi"), "ok")
        self.assertEqual(calls["n"], 2)

        with self.assertRaises(ProviderError):
            with_retry(lambda: (_ for _ in ()).throw(ProviderError("fail")), max_retries=1, backoff_seconds=0.0)

        with self.assertRaises(ProviderUnavailableError):
            GroqLiteLLMProvider(AppConfig.from_env({"APP_ENV": "test"})).generate("hi")


if __name__ == "__main__":
    unittest.main()
