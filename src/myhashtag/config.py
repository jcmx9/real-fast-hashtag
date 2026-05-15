"""Runtime configuration loaded from env vars and .env files."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from myhashtag.exceptions import ConfigError


class Settings(BaseSettings):
    """All runtime settings for myhashtag.

    Values are loaded from (in order of precedence):

    1. Explicit constructor arguments
    2. Environment variables (prefixed `MYHASHTAG_`, except the Anthropic
       key which keeps its conventional name)
    3. `.env` in the current directory
    4. `~/.myhashtag.env`
    5. `~/.env`
    """

    model_config = SettingsConfigDict(
        env_prefix="MYHASHTAG_",
        env_file=(".env", str(Path.home() / ".myhashtag.env"), str(Path.home() / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")
    anthropic_model: str = "claude-sonnet-4-6"
    max_tokens: int = 2048
    cache_dir: Path = Field(default_factory=lambda: Path.home() / ".cache" / "myhashtag")
    verbosity: int = 1

    def require_api_key(self) -> str:
        """Return the API key or raise ConfigError if missing."""
        if not self.anthropic_api_key:
            raise ConfigError("ANTHROPIC_API_KEY is not set. Add it to .env or export it.")
        return self.anthropic_api_key
