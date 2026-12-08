"""ClaudeExtractor with a stubbed client: checks the parsing/validation, not the model."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("anthropic")

from app.extractors import build_extractor  # noqa: E402
from app.extractors.claude import ClaudeExtractor  # noqa: E402
from app.extractors.common import ExtractionError  # noqa: E402


class StubMessages:
    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.text = text
        self.stop_reason = stop_reason
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text)],
        )


def make(payload, stop_reason: str = "end_turn", effort: str = "low") -> tuple[ClaudeExtractor, StubMessages]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    messages = StubMessages(text, stop_reason)
    return ClaudeExtractor(SimpleNamespace(messages=messages), "test-deployment", effort), messages


def test_parses_structured_output_into_the_contract():
    extractor, messages = make({
        "name": "架空 太郎",
        "skills": ["PHP"],
        "work_histories": [{"company": "A社", "started_on": "2020-04", "ended_on": None}],
        "warnings": ["ふりがなが記載されていません"],
    })

    result = extractor.extract("履歴書テキスト")

    assert result.extractor == "claude:test-deployment"
    assert result.reasoning_effort == "low"
    assert result.fields.name == "架空 太郎"
    assert result.fields.work_histories[0].company == "A社"
    assert result.warnings == ["ふりがなが記載されていません"]
    call = messages.calls[0]
    assert call["model"] == "test-deployment"
    assert call["output_config"]["effort"] == "low"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "tool_choice" not in call  # forced tool use is rejected by newer Claude models


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_an_unfinished_reply_is_an_error(stop_reason):
    extractor, _ = make({"name": "x"}, stop_reason=stop_reason)

    with pytest.raises(ExtractionError, match=stop_reason):
        extractor.extract("text")


def test_non_json_is_an_error():
    extractor, _ = make("not json")

    with pytest.raises(ExtractionError):
        extractor.extract("text")


def test_an_unknown_effort_is_rejected():
    with pytest.raises(RuntimeError, match="CLAUDE_EFFORT"):
        make({}, effort="extreme")


def test_build_extractor_reads_foundry_settings(monkeypatch):
    monkeypatch.setenv("EXTRACTOR_PROVIDER", "claude")
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_RESOURCE", "example-resource")
    monkeypatch.setenv("CLAUDE_EFFORT", "medium")
    monkeypatch.delenv("CLAUDE_DEPLOYMENT", raising=False)

    extractor = build_extractor()

    assert isinstance(extractor, ClaudeExtractor)
    assert extractor.deployment == "claude-haiku-5-5"
    assert extractor.effort == "medium"
    assert str(extractor.client.base_url) == "https://example-resource.services.ai.azure.com/anthropic/"


def test_build_extractor_without_credentials_fails_clearly(monkeypatch):
    monkeypatch.setenv("EXTRACTOR_PROVIDER", "claude")
    monkeypatch.delenv("ANTHROPIC_FOUNDRY_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="ANTHROPIC_FOUNDRY_API_KEY"):
        build_extractor()
