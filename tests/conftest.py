"""Pytest configuration and fixtures."""

import pytest


@pytest.fixture
def sample_hashtags() -> list[str]:
    """Sample hashtag list for testing."""
    return ["#test1", "#test2", "#test3", "#test4", "#test5"]
