"""Tests for the image analyzer module."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from real_fast_hashtag.config import Settings
from real_fast_hashtag.core.image_analyzer import (
    TOOL_NAME,
    ImageAnalysisResult,
    ImageAnalyzer,
)
from real_fast_hashtag.exceptions import AnalysisError, ConfigError


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Settings:
    """Settings instance with a fake key and an isolated cache dir."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    return Settings(cache_dir=tmp_path / "cache")


class TestImageAnalysisResult:
    """Tests for ImageAnalysisResult dataclass."""

    def test_default_values(self) -> None:
        result = ImageAnalysisResult()
        assert result.exif is None
        assert result.title_en is None
        assert result.caption_en == []
        assert result.comment_de == []
        assert result.location_tag is None

    def test_with_values(self) -> None:
        result = ImageAnalysisResult(
            title_en="Test Title",
            title_de="Testtitel",
            caption_en=["#test", "#photo"],
            location_tag="#paris",
        )
        assert result.title_en == "Test Title"
        assert result.caption_en == ["#test", "#photo"]
        assert result.location_tag == "#paris"


class TestImageAnalyzerInit:
    """Construction/configuration of ImageAnalyzer."""

    def test_supported_formats(self) -> None:
        assert ".jpg" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".png" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".webp" in ImageAnalyzer.SUPPORTED_FORMATS

    def test_init_without_key_raises_config_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        empty_settings = Settings(anthropic_api_key="", cache_dir=tmp_path, _env_file=None)
        with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
            ImageAnalyzer(settings=empty_settings)

    def test_init_with_key_succeeds(self, settings: Settings) -> None:
        analyzer = ImageAnalyzer(settings=settings)
        assert analyzer.settings is settings
        assert analyzer.client is not None

    def test_analyze_nonexistent_file(self, settings: Settings) -> None:
        analyzer = ImageAnalyzer(settings=settings)
        with pytest.raises(FileNotFoundError):
            analyzer.analyze("/nonexistent/image.jpg")

    def test_analyze_unsupported_format(self, settings: Settings, tmp_path: Path) -> None:
        bad = tmp_path / "test.bmp"
        bad.write_bytes(b"fake")
        analyzer = ImageAnalyzer(settings=settings)
        with pytest.raises(ValueError, match="Unsupported image format"):
            analyzer.analyze(bad)


class TestImageAnalyzerHelpers:
    """Static / pure helpers."""

    def test_get_media_type(self) -> None:
        assert ImageAnalyzer._get_media_type(".jpg") == "image/jpeg"
        assert ImageAnalyzer._get_media_type(".jpeg") == "image/jpeg"
        assert ImageAnalyzer._get_media_type(".png") == "image/png"
        assert ImageAnalyzer._get_media_type(".gif") == "image/gif"
        assert ImageAnalyzer._get_media_type(".webp") == "image/webp"
        assert ImageAnalyzer._get_media_type(".unknown") == "image/jpeg"

    def test_clean_location_strips_unknown(self) -> None:
        assert ImageAnalyzer._clean_location(None) is None
        assert ImageAnalyzer._clean_location("") is None
        assert ImageAnalyzer._clean_location("unknown") is None
        assert ImageAnalyzer._clean_location("Unbekannt") is None
        assert ImageAnalyzer._clean_location("  Berlin, Germany  ") == "Berlin, Germany"

    def test_build_exif_context_empty(self, settings: Settings) -> None:
        analyzer = ImageAnalyzer(settings=settings)
        assert analyzer._build_exif_context(None) == ""

    def test_build_dynamic_prompt(self, settings: Settings) -> None:
        analyzer = ImageAnalyzer(settings=settings)
        assert analyzer._build_dynamic_prompt("", None) == ""
        assert "EXIF" in analyzer._build_dynamic_prompt("EXIF here", None)
        out = analyzer._build_dynamic_prompt("E", "U")
        assert "E" in out and "U" in out


class TestImageAnalyzerToolCall:
    """End-to-end with a mocked Anthropic client."""

    @staticmethod
    def _tool_response() -> MagicMock:
        block = MagicMock()
        block.type = "tool_use"
        block.name = TOOL_NAME
        block.input = {
            "title_en": "Golden Hour",
            "title_de": "Goldene Stunde",
            "desc_en": "A sunset.",
            "desc_de": "Ein Sonnenuntergang.",
            "caption_en": ["#sunset"],
            "caption_de": ["#sonnenuntergang"],
            "comment_en": ["#photography"],
            "comment_de": ["#fotografie"],
            "location_en": "Berlin, Germany",
            "location_de": "Berlin, Deutschland",
        }
        resp = MagicMock()
        resp.content = [block]
        return resp

    def test_analyze_parses_tool_call(self, settings: Settings) -> None:
        # Reuse the bundled fixture image.
        fixture = Path(__file__).parent / "fixtures" / "sample.jpg"
        analyzer = ImageAnalyzer(settings=settings)
        analyzer.client = MagicMock()
        analyzer.client.messages.create.return_value = self._tool_response()
        # Stub the EXIF reader so we don't hit the network for geocoding.
        analyzer.exif_reader = MagicMock()
        analyzer.exif_reader.read.return_value.location = None
        analyzer.exif_reader.read.return_value.camera_display = None
        analyzer.exif_reader.read.return_value.date_taken = None
        analyzer.exif_reader.read.return_value.title = None
        analyzer.exif_reader.read.return_value.description = None
        analyzer.exif_reader.read.return_value.keywords = []

        result = analyzer.analyze(fixture)

        assert result.title_en == "Golden Hour"
        assert result.title_de == "Goldene Stunde"
        assert result.caption_en == ["#sunset"]
        assert result.comment_de == ["#fotografie"]
        assert result.location_en == "Berlin, Germany"
        # Tool-call invocation forwarded cache_control + tool_choice.
        kwargs = analyzer.client.messages.create.call_args.kwargs
        assert kwargs["tool_choice"]["name"] == TOOL_NAME
        assert kwargs["system"][0]["cache_control"] == {"type": "ephemeral"}

    def test_analyze_raises_when_no_tool_use(self, settings: Settings) -> None:
        fixture = Path(__file__).parent / "fixtures" / "sample.jpg"
        analyzer = ImageAnalyzer(settings=settings)
        text_block = MagicMock()
        text_block.type = "text"
        resp = MagicMock()
        resp.content = [text_block]
        analyzer.client = MagicMock()
        analyzer.client.messages.create.return_value = resp
        analyzer.exif_reader = MagicMock()
        analyzer.exif_reader.read.return_value.location = None
        analyzer.exif_reader.read.return_value.camera_display = None
        analyzer.exif_reader.read.return_value.date_taken = None
        analyzer.exif_reader.read.return_value.title = None
        analyzer.exif_reader.read.return_value.description = None
        analyzer.exif_reader.read.return_value.keywords = []

        with pytest.raises(AnalysisError, match="tool call"):
            analyzer.analyze(fixture)


class TestLocationTags:
    """_set_location_tags fallback logic."""

    def test_from_ai_location(self, settings: Settings) -> None:
        analyzer = ImageAnalyzer(settings=settings)
        result = ImageAnalysisResult(location_en="Paris, France", location_de="Paris, Frankreich")
        with patch.object(analyzer, "exif_reader"):
            analyzer._set_location_tags(result)
        assert result.location_tag == "#paris"
        assert result.country_tag_en == "#france"
        assert result.country_tag_de == "#frankreich"


class TestRetryOnTransientErrors:
    """The tenacity-wrapped _invoke_model retries on transient failures."""

    @staticmethod
    def _tool_response() -> MagicMock:
        block = MagicMock()
        block.type = "tool_use"
        block.name = TOOL_NAME
        block.input = {
            "title_en": "X",
            "title_de": "X",
            "desc_en": "X",
            "desc_de": "X",
            "caption_en": [],
            "caption_de": [],
            "comment_en": [],
            "comment_de": [],
            "location_en": "",
            "location_de": "",
        }
        resp = MagicMock()
        resp.content = [block]
        return resp

    def test_retries_then_succeeds(self, settings: Settings) -> None:
        from anthropic import APIConnectionError

        fixture = Path(__file__).parent / "fixtures" / "sample.jpg"
        analyzer = ImageAnalyzer(settings=settings)
        analyzer.exif_reader = MagicMock()
        analyzer.exif_reader.read.return_value.location = None
        analyzer.exif_reader.read.return_value.camera_display = None
        analyzer.exif_reader.read.return_value.date_taken = None
        analyzer.exif_reader.read.return_value.title = None
        analyzer.exif_reader.read.return_value.description = None
        analyzer.exif_reader.read.return_value.keywords = []
        analyzer.client = MagicMock()
        # First call raises, second succeeds.
        analyzer.client.messages.create.side_effect = [
            APIConnectionError(request=MagicMock()),
            self._tool_response(),
        ]
        result = analyzer.analyze(fixture)
        assert result.title_en == "X"
        assert analyzer.client.messages.create.call_count == 2


class TestPrepareImage:
    """The progressive shrinker / base64 encoder."""

    def test_small_image_returned_as_is(self, settings: Settings, tmp_path: Path) -> None:
        # Build a tiny valid JPEG under the limit.
        from PIL import Image as PILImage

        path = tmp_path / "tiny.jpg"
        PILImage.new("RGB", (16, 16), "red").save(path, format="JPEG")
        analyzer = ImageAnalyzer(settings=settings)
        data, media_type = analyzer._prepare_image(path)
        assert media_type == "image/jpeg"
        assert len(data) > 0

    def test_large_image_gets_resized(self, settings: Settings, tmp_path: Path) -> None:
        # Random noise compresses poorly; 4000x4000 random JPEG comes in
        # well above 4.5 MB, forcing the resize/quality-reduction loop.
        import secrets

        from PIL import Image as PILImage

        path = tmp_path / "big.jpg"
        random_bytes = secrets.token_bytes(4000 * 4000 * 3)
        img = PILImage.frombytes("RGB", (4000, 4000), random_bytes)
        img.save(path, format="JPEG", quality=95)
        assert path.stat().st_size > 4_500_000

        analyzer = ImageAnalyzer(settings=settings)
        data, media_type = analyzer._prepare_image(path)
        assert media_type == "image/jpeg"
        # Decoded payload must fit under the API limit.
        import base64

        assert len(base64.b64decode(data)) <= 4_500_000
