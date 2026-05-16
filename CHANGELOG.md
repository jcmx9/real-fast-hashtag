# Changelog

All notable changes to this project will be documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [26.5.1] - 2026-05-16

### Changed (BREAKING)
- **Project renamed from `myhashtag` to `real-fast-hashtag`.**
- **CLI command renamed from `myhashtag` to `rfhashtag`.**
- Python package import renamed from `myhashtag` to `real_fast_hashtag`.
- Environment-variable prefix `MYHASHTAG_` → `RFHASHTAG_` (the
  `ANTHROPIC_API_KEY` env var is unchanged).
- `.env` fallback paths: `~/.myhashtag.env` → `~/.rfhashtag.env`.
- Geocode cache directory: `~/.cache/myhashtag` → `~/.cache/rfhashtag`.
- Nominatim user-agent: `myhashtag-cli` → `rfhashtag-cli`.
- GitHub repository renamed: `jcmx9/myhashtag` → `jcmx9/real-fast-hashtag`
  (the old URL still redirects).

### Migration
```bash
uv tool uninstall myhashtag
uv tool install git+https://github.com/jcmx9/real-fast-hashtag.git
mv ~/.myhashtag.env ~/.rfhashtag.env   # if you used a per-user env file
mv ~/.cache/myhashtag ~/.cache/rfhashtag  # to keep the geocode cache
# Any MYHASHTAG_* env vars in your shell config need to be renamed.
```

## [26.5.0] - 2026-05-16

### Changed
- **Switched versioning scheme from SemVer to CalVer (`YY.M.MICRO`)** to
  match the repository convention in `~/GitHub/CLAUDE.md`. The first
  CalVer release is `26.5.0`; previous SemVer tags (`v0.1.0`, `v0.2.2`)
  have been retired.
- Added `[tool.bumpversion]` to `pyproject.toml` so future bumps run
  through `bump-my-version`.

## [0.2.2] - 2026-05-16 (retired)

### Security / Privacy
- **History rewrite.** All commits before this release have been
  scrubbed of `tests/fixtures/sample.jpg`, which previously was a real
  iPhone 15 Pro Max photograph carrying GPS coordinates, Lightroom
  `DocumentID`, original filename, and a full XMP block. The fixture
  has been replaced with a synthetic 64×64 JPEG containing only
  placeholder EXIF (`TestCamera` / `Model 1` / dummy exposure). Tags
  `v0.2.0` and `v0.2.1` were deleted; commit SHAs across the
  repository have all changed.

### Changed
- Coverage floor lowered from 80 % to 78 %: the scrubbed fixture no
  longer transparently exercises `_extract_iptc` / `_extract_xmp` (PIL
  has no IPTC writer, so programmatic re-injection is impractical).

## [0.2.1] - 2026-05-16

### Fixed
- `ExifReader.read` was missing tags from the Exif sub-IFD (0x8769) —
  lens, date, focal length, aperture, ISO, shutter speed silently
  returned `None` since the switch from `_getexif()` to `getexif()`.
  Sub-IFD is now merged into the labeled tag dictionary, restoring
  full camera metadata.

### Changed
- IPTC and XMP extraction now run even when an image carries no EXIF
  block. Previously a missing EXIF section short-circuited the whole
  reader before IPTC/XMP could be parsed.

### Security
- XMP parsing now goes through `defusedxml.ElementTree` instead of
  `re.search` / stdlib `xml.etree`, which hardens against XXE,
  billion-laughs, and external-entity attacks in attacker-controlled
  images. New runtime dep `defusedxml>=0.7`, plus `types-defusedxml`
  in the dev group.

### Tests
- Programmatic JPEG factory (`tests/_metadata_factory.py`) builds in-
  memory images with arbitrary EXIF / GPS / XMP metadata via piexif,
  enabling true end-to-end tests of `ExifReader.read`.
- New tests cover EXIF sub-IFD parsing, GPS reverse-geocoding with the
  cache hit path, Dublin Core XMP extraction, malformed-XMP resilience,
  `_get_location_strings` for EXIF and AI fallback branches, the CLI
  verbosity flags, `_configure_logging` at all four levels, the
  `_prepare_image` resize/quality loop on >4.5 MB images, and the
  tenacity retry on `APIConnectionError`.
- Coverage floor (`fail_under`) raised from 70 % to 80 %.

## [0.2.0] - 2026-05-16

### Added
- GitHub Actions release workflow (`.github/workflows/release.yml`):
  triggered by `v*` tags, builds wheel + sdist with uv and uploads them
  to an auto-generated GitHub release.
- Dependabot config (`.github/dependabot.yml`): weekly pip +
  github-actions updates targeting `dev`, grouped dev-dependency bumps.
- `SECURITY.md` (private vulnerability reporting channel).
- `CONTRIBUTING.md` (workflow, PR checklist, branch naming).
- `.github/CODEOWNERS` (default reviewer = `@jcmx9`).
- GitHub Actions CI workflow (`.github/workflows/ci.yml`): ruff lint +
  format + mypy strict + pytest with coverage, matrixed over Python
  3.12/3.13/3.14, runs on every push and PR against `main` or `dev`.
- `.pre-commit-config.yaml` with ruff, ruff-format, and the standard
  hygiene hooks (trailing whitespace, EOL, YAML/TOML syntax, large-file
  guard, merge-conflict, private-key detection).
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
- `ImageAnalyzer.is_available()` (replaced by `Settings.require_api_key`).
- The fragile text-parsing path in `ImageAnalyzer._parse_response` /
  `_parse_hashtags` (model now returns structured data via tool use).

### Added (branch 3: feat/api-resilience-and-cli-polish)
- `myhashtag.config.Settings` (pydantic-settings) — single source for
  API key, model, max tokens, cache dir, verbosity. Reads `.env`,
  `~/.myhashtag.env`, `~/.env` in that order.
- Anthropic call uses **forced tool use** (`emit_hashtag_analysis`) with
  a JSON schema, removing brittle string parsing of the model's reply.
- **Prompt caching** (`cache_control: ephemeral`) on the static system
  prompt cuts repeat-call cost dramatically.
- **Retry with exponential backoff** (`tenacity`) on `APIStatusError` /
  `APIConnectionError`; `AuthenticationError` and `BadRequestError`
  fail fast as `AnalysisError`.
- `--version` / `-V` flag and a 4-level verbosity system (`-Q` silent,
  default, `-v` verbose, `-vv` debug). Console logging is wired up from
  the verbosity level.
- Interactive `Prompt.ask` is now TTY-gated; the CLI no longer hangs in
  pipelines or cron jobs.
- `load_dotenv()` calls moved into the CLI callback (no more
  import-time side effects).
- SQLite-backed `GeocodeCache` under `~/.cache/myhashtag/geocode.sqlite`
  (90-day TTL, coordinates rounded to 4 decimals) plus a
  `geopy.extra.rate_limiter.RateLimiter` (1.1 s) to honour the
  Nominatim ToS.
- Tests for `Settings`, `GeocodeCache`, the tool-call parsing path, the
  CLI integration (mocked analyzer), the `--version` flag, IPTC decoding,
  and corrupt-image robustness. Coverage rose from ~36 % to ~71 %.

### Changed (branch 3)
- `pyproject.toml` adds `pydantic`, `pydantic-settings`, and `tenacity`.
- `ImageAnalyzer.__init__(api_key=...)` → `ImageAnalyzer(settings=...)`.
- API errors surface as `AnalysisError` (exit code 3) instead of a
  generic `RuntimeError`.

## [0.1.0] - 2026-03-02

### Added
- First working release: Claude Vision image analysis, EXIF reverse
  geocoding via Nominatim, DDGS context enrichment, bilingual hashtag
  generation.

[Unreleased]: https://github.com/jcmx9/real-fast-hashtag/compare/v26.5.1...HEAD
[26.5.1]: https://github.com/jcmx9/real-fast-hashtag/releases/tag/v26.5.1
[26.5.0]: https://github.com/jcmx9/real-fast-hashtag/releases/tag/v26.5.0
