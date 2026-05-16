"""Tests for the Settings module."""

from pathlib import Path

import pytest

from real_fast_hashtag.config import Settings
from real_fast_hashtag.exceptions import ConfigError


def test_require_api_key_raises_when_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = Settings(anthropic_api_key="", cache_dir=tmp_path, _env_file=None)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        s.require_api_key()


def test_require_api_key_returns_when_set(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    s = Settings(cache_dir=tmp_path)
    assert s.require_api_key() == "sk-test"


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    s = Settings(cache_dir=tmp_path)
    assert s.anthropic_model.startswith("claude-")
    assert s.max_tokens >= 1024
    assert s.verbosity == 1
