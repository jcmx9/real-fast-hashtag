"""Tests for the CLI logging configuration helper."""

import logging

from real_fast_hashtag.cli import _configure_logging


def _root_handler_levels() -> list[int]:
    return [h.level for h in logging.getLogger().handlers]


def test_silent_attaches_null_handler() -> None:
    _configure_logging(0)
    handlers = logging.getLogger().handlers
    assert handlers, "expected a null handler attached at verbosity 0"
    assert all(isinstance(h, logging.NullHandler) for h in handlers)


def test_default_attaches_info_stream_handler() -> None:
    _configure_logging(1)
    levels = _root_handler_levels()
    assert logging.INFO in levels
    assert logging.getLogger().level == logging.INFO


def test_verbose_keeps_info_level() -> None:
    _configure_logging(2)
    assert logging.getLogger().level == logging.INFO


def test_debug_promotes_to_debug() -> None:
    _configure_logging(3)
    assert logging.getLogger().level == logging.DEBUG
    levels = _root_handler_levels()
    assert logging.DEBUG in levels


def test_reconfiguring_replaces_handlers() -> None:
    _configure_logging(1)
    first_count = len(logging.getLogger().handlers)
    _configure_logging(3)
    second_count = len(logging.getLogger().handlers)
    # No handler accumulation across calls.
    assert second_count == first_count
