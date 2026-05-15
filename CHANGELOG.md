# Changelog

All notable changes to this project will be documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Initial project skeleton committed to a fresh git repository.
- Project author identity, `.gitignore`, `.env.example`, `LICENSE` (MIT),
  `README.md`, and this changelog.
- Custom exception hierarchy in `myhashtag.exceptions` (`MyHashtagError`,
  `ConfigError`, `AnalysisError`, `GeocodingError`).
- `py.typed` marker (PEP 561).
- Module-level loggers and per-module `logger.debug(..., exc_info=True)`
  for previously-silent EXIF/IPTC/XMP/DDGS failures.
- User-supplied search queries are now stripped and length-capped
  (500 chars) before being passed to DDGS or the LLM.

### Changed
- `claude.md` renamed to `CLAUDE.md` to match repository convention.
- `pyproject.toml` author switched to repository identity (`jcmx9`).
- Build backend switched from `setuptools` to `hatchling`; version is now
  read dynamically from `src/myhashtag/__init__.py`.
- `requires-python` raised to `>=3.12`; ruff/mypy targets aligned to py314.
- Ruff ruleset broadened (`A`, `PTH`, `PL`, `RUF`).
- `ExifReader` now uses the public `img.getexif()` API plus
  `Exif.get_ifd(0x8825)` for GPS data instead of the private
  `_getexif()`.
- Broad `except Exception: pass` blocks replaced with specific exception
  tuples plus debug logging in `exif_reader.py`, `web_search.py`, and
  `cli.py`.

### Removed
- `requirements.txt` (drifted from `pyproject.toml`; `uv.lock` is the
  authoritative pin).
- `ExifReader.COUNTRY_TRANSLATIONS` (dead code — translations come from
  Nominatim).

## [0.1.0] - 2026-03-02

### Added
- First working release: Claude Vision image analysis, EXIF reverse
  geocoding via Nominatim, DDGS context enrichment, bilingual hashtag
  generation.
