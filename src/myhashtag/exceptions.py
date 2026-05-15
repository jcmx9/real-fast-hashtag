"""Custom exception hierarchy for myhashtag."""


class MyHashtagError(Exception):
    """Base exception for all myhashtag errors."""

    exit_code: int = 1


class ConfigError(MyHashtagError):
    """Configuration or environment is invalid (missing API key, bad path)."""

    exit_code = 2


class AnalysisError(MyHashtagError):
    """Image analysis via the Anthropic API failed."""

    exit_code = 3


class GeocodingError(MyHashtagError):
    """Reverse geocoding via Nominatim failed."""

    exit_code = 4
