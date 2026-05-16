"""Tests for the SQLite-backed geocode cache."""

from pathlib import Path

from real_fast_hashtag.core.exif_reader import GeocodeCache


def test_set_then_get_round_trip(tmp_path: Path) -> None:
    cache = GeocodeCache(tmp_path)
    addr = {"city": "Cologne", "country": "Germany"}
    cache.set(50.94, 6.96, "en", addr)
    assert cache.get(50.94, 6.96, "en") == addr


def test_get_miss_returns_none(tmp_path: Path) -> None:
    cache = GeocodeCache(tmp_path)
    assert cache.get(0.0, 0.0, "en") is None


def test_lang_isolates_entries(tmp_path: Path) -> None:
    cache = GeocodeCache(tmp_path)
    cache.set(48.0, 11.0, "en", {"city": "Munich"})
    cache.set(48.0, 11.0, "de", {"city": "München"})
    assert cache.get(48.0, 11.0, "en") == {"city": "Munich"}
    assert cache.get(48.0, 11.0, "de") == {"city": "München"}


def test_precision_rounding(tmp_path: Path) -> None:
    cache = GeocodeCache(tmp_path)
    cache.set(50.93751234, 6.96031234, "en", {"city": "Cologne"})
    # Same key after rounding to 4 decimals.
    assert cache.get(50.93754321, 6.96034321, "en") == {"city": "Cologne"}
