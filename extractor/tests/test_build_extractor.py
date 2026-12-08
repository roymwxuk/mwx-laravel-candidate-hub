"""build_extractor(): picks the backend from EXTRACTOR_PROVIDER."""

from __future__ import annotations

import sys

import pytest

from app.extractors import build_extractor
from app.extractors.mock import RuleBasedExtractor


def test_mock_is_the_default(monkeypatch):
    monkeypatch.delenv("EXTRACTOR_PROVIDER", raising=False)

    assert isinstance(build_extractor(), RuleBasedExtractor)


def test_claude_without_its_sdk_fails_with_a_clear_message(monkeypatch):
    # Simulate the default image, where the Claude SDK is not installed.
    monkeypatch.setenv("EXTRACTOR_PROVIDER", "claude")
    monkeypatch.setitem(sys.modules, "anthropic", None)
    monkeypatch.delitem(sys.modules, "app.extractors.claude", raising=False)

    with pytest.raises(RuntimeError, match="pip install anthropic"):
        build_extractor()
