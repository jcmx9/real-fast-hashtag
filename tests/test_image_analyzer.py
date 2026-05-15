"""Tests for the image analyzer module."""

import pytest

from myhashtag.core.image_analyzer import ImageAnalysisResult, ImageAnalyzer


class TestImageAnalysisResult:
    """Tests for ImageAnalysisResult dataclass."""

    def test_default_values(self) -> None:
        """Test that result has correct default values."""
        result = ImageAnalysisResult()
        assert result.exif is None
        assert result.title_en is None
        assert result.title_de is None
        assert result.caption_en == []
        assert result.caption_de == []
        assert result.comment_en == []
        assert result.comment_de == []
        assert result.location_tag is None

    def test_with_values(self) -> None:
        """Test result with assigned values."""
        result = ImageAnalysisResult(
            title_en="Test Title",
            title_de="Testtitel",
            caption_en=["#test", "#photo"],
            location_tag="#paris",
        )
        assert result.title_en == "Test Title"
        assert result.title_de == "Testtitel"
        assert result.caption_en == ["#test", "#photo"]
        assert result.location_tag == "#paris"


class TestImageAnalyzer:
    """Tests for ImageAnalyzer class."""

    def test_supported_formats(self) -> None:
        """Test that supported formats are defined."""
        assert ".jpg" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".jpeg" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".png" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".gif" in ImageAnalyzer.SUPPORTED_FORMATS
        assert ".webp" in ImageAnalyzer.SUPPORTED_FORMATS

    def test_is_available_without_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test is_available returns False without API key."""
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        assert ImageAnalyzer.is_available() is False

    def test_is_available_with_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test is_available returns True with API key."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        assert ImageAnalyzer.is_available() is True

    def test_init_without_key_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that initializing without API key raises ValueError."""
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(ValueError, match="No API key"):
            ImageAnalyzer()

    def test_analyze_nonexistent_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that analyzing nonexistent file raises FileNotFoundError."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        analyzer = ImageAnalyzer()
        with pytest.raises(FileNotFoundError):
            analyzer.analyze("/nonexistent/image.jpg")

    def test_analyze_unsupported_format(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
    ) -> None:
        """Test that unsupported format raises ValueError."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        # Create a temp file with unsupported extension
        temp_file = tmp_path / "test.bmp"
        temp_file.write_bytes(b"fake image data")

        analyzer = ImageAnalyzer()
        with pytest.raises(ValueError, match="Unsupported image format"):
            analyzer.analyze(temp_file)

    def test_get_media_type(self) -> None:
        """Test media type detection."""
        assert ImageAnalyzer._get_media_type(".jpg") == "image/jpeg"
        assert ImageAnalyzer._get_media_type(".jpeg") == "image/jpeg"
        assert ImageAnalyzer._get_media_type(".png") == "image/png"
        assert ImageAnalyzer._get_media_type(".gif") == "image/gif"
        assert ImageAnalyzer._get_media_type(".webp") == "image/webp"
        # Unknown defaults to jpeg
        assert ImageAnalyzer._get_media_type(".unknown") == "image/jpeg"

    def test_parse_hashtags(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test hashtag parsing."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        analyzer = ImageAnalyzer()

        # With # prefix
        result = analyzer._parse_hashtags("#tag1 #tag2 #tag3")
        assert result == ["#tag1", "#tag2", "#tag3"]

        # Without # prefix
        result = analyzer._parse_hashtags("tag1 tag2 tag3")
        assert result == ["#tag1", "#tag2", "#tag3"]

        # Mixed
        result = analyzer._parse_hashtags("#tag1 tag2 #tag3")
        assert result == ["#tag1", "#tag2", "#tag3"]

        # Comma-separated
        result = analyzer._parse_hashtags("#tag1, #tag2, #tag3")
        assert result == ["#tag1", "#tag2", "#tag3"]

    def test_parse_response(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test response parsing."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        analyzer = ImageAnalyzer()

        response_text = """TITLE_EN: Golden Hour
TITLE_DE: Goldene Stunde
DESC_EN: A beautiful sunset over the city.
DESC_DE: Ein wunderschöner Sonnenuntergang über der Stadt.
CAPTION_EN: #goldenhour #sunset #cityview
CAPTION_DE: #goldenestunde #sonnenuntergang
COMMENT_EN: #photography #streetphotography #urban
COMMENT_DE: #fotografie #strassenfotografie
LOCATION_EN: Berlin, Germany
LOCATION_DE: Berlin, Deutschland"""

        result = analyzer._parse_response(response_text)

        assert result["title_en"] == "Golden Hour"
        assert result["title_de"] == "Goldene Stunde"
        assert result["desc_en"] == "A beautiful sunset over the city."
        assert result["caption_en"] == ["#goldenhour", "#sunset", "#cityview"]
        assert result["comment_en"] == ["#photography", "#streetphotography", "#urban"]
        assert result["location_en"] == "Berlin, Germany"
        assert result["location_de"] == "Berlin, Deutschland"

    def test_parse_response_unknown_location(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that unknown location is set to None."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        analyzer = ImageAnalyzer()

        response_text = """TITLE_EN: Test
LOCATION_EN: unknown
LOCATION_DE: unbekannt"""

        result = analyzer._parse_response(response_text)
        assert result["location_en"] is None
        assert result["location_de"] is None
