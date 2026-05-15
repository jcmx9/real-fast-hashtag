"""Tests for the EXIF reader module."""

from datetime import datetime
from pathlib import Path

import pytest

from myhashtag.core.exif_reader import ExifData, ExifReader, LocationInfo


class TestLocationInfo:
    """Tests for LocationInfo dataclass."""

    def test_basic_location(self) -> None:
        """Test basic location creation."""
        loc = LocationInfo(latitude=50.9375, longitude=6.9603)
        assert loc.latitude == 50.9375
        assert loc.longitude == 6.9603
        assert loc.city is None
        assert loc.country is None

    def test_full_location(self) -> None:
        """Test location with all fields."""
        loc = LocationInfo(
            latitude=50.9375,
            longitude=6.9603,
            city_en="Cologne",
            city_de="Köln",
            country_en="Germany",
            country_de="Deutschland",
            region_en="North Rhine-Westphalia",
            region_de="Nordrhein-Westfalen",
            district_en="Altstadt-Nord",
            district_de="Altstadt-Nord",
            location_tag="#cologne",
            district_tag="#altstadtnord",
            region_tag="#northrhinewestphalia",
            country_tag_en="#germany",
            country_tag_de="#deutschland",
        )
        # Test new fields
        assert loc.city_en == "Cologne"
        assert loc.city_de == "Köln"
        assert loc.country_en == "Germany"
        assert loc.country_de == "Deutschland"
        assert loc.region_en == "North Rhine-Westphalia"
        assert loc.district_en == "Altstadt-Nord"
        assert loc.location_tag == "#cologne"
        assert loc.district_tag == "#altstadtnord"
        assert loc.region_tag == "#northrhinewestphalia"
        assert loc.country_tag_en == "#germany"
        assert loc.country_tag_de == "#deutschland"
        # Test backwards compatibility properties
        assert loc.city == "Cologne"
        assert loc.country == "Germany"


class TestExifData:
    """Tests for ExifData dataclass."""

    def test_default_values(self) -> None:
        """Test default values."""
        exif = ExifData()
        assert exif.date_taken is None
        assert exif.camera_make is None
        assert exif.camera_model is None
        assert exif.location is None

    def test_camera_display_both(self) -> None:
        """Test camera display with make and model."""
        exif = ExifData(camera_make="Leica", camera_model="Q3")
        assert exif.camera_display == "Leica Q3"

    def test_camera_display_model_includes_make(self) -> None:
        """Test camera display when model includes make."""
        exif = ExifData(camera_make="Leica", camera_model="Leica Q3")
        assert exif.camera_display == "Leica Q3"

    def test_camera_display_only_model(self) -> None:
        """Test camera display with only model."""
        exif = ExifData(camera_model="iPhone 15 Pro Max")
        assert exif.camera_display == "iPhone 15 Pro Max"

    def test_camera_display_only_make(self) -> None:
        """Test camera display with only make."""
        exif = ExifData(camera_make="Canon")
        assert exif.camera_display == "Canon"

    def test_date_display(self) -> None:
        """Test date display formatting."""
        exif = ExifData(date_taken=datetime(2024, 1, 15, 14, 30, 0))
        assert exif.date_display == "15.01.2024"

    def test_date_display_none(self) -> None:
        """Test date display when no date."""
        exif = ExifData()
        assert exif.date_display is None


class TestExifReader:
    """Tests for ExifReader class."""

    def test_read_nonexistent_file(self) -> None:
        """Test reading nonexistent file raises error."""
        reader = ExifReader()
        with pytest.raises(FileNotFoundError):
            reader.read("/nonexistent/file.jpg")

    def test_parse_datetime_valid(self) -> None:
        """Test parsing valid EXIF datetime."""
        reader = ExifReader()
        result = reader._parse_datetime("2024:01:15 14:30:00")
        assert result == datetime(2024, 1, 15, 14, 30, 0)

    def test_parse_datetime_invalid(self) -> None:
        """Test parsing invalid datetime returns None."""
        reader = ExifReader()
        assert reader._parse_datetime("invalid") is None
        assert reader._parse_datetime(None) is None
        assert reader._parse_datetime("") is None

    def test_clean_string(self) -> None:
        """Test string cleaning."""
        reader = ExifReader()
        assert reader._clean_string("test") == "test"
        assert reader._clean_string("test\x00") == "test"
        assert reader._clean_string("  test  ") == "test"
        assert reader._clean_string(b"test") == "test"
        assert reader._clean_string(None) is None

    def test_convert_to_degrees(self) -> None:
        """Test GPS coordinate conversion."""
        reader = ExifReader()

        # (degrees, minutes, seconds)
        result = reader._convert_to_degrees((50, 56, 15.0))
        assert abs(result - 50.9375) < 0.0001

        # Invalid input
        assert reader._convert_to_degrees(None) is None
        assert reader._convert_to_degrees((50,)) is None
        assert reader._convert_to_degrees((50, 56)) is None

    def test_make_tag(self) -> None:
        reader = ExifReader()
        assert reader._make_tag("Cologne") == "#cologne"
        assert reader._make_tag("New York") == "#newyork"
        assert reader._make_tag("Stratford-upon-Avon") == "#stratforduponavon"

    def test_decode_iptc_bytes_utf8(self) -> None:
        reader = ExifReader()
        assert reader._decode_iptc_value(b"Hello") == "Hello"

    def test_decode_iptc_bytes_latin1_fallback(self) -> None:
        reader = ExifReader()
        # 0xe4 ("ä" in latin-1) is invalid as standalone UTF-8.
        assert reader._decode_iptc_value(b"\xe4") == "ä"

    def test_decode_iptc_str_passthrough(self) -> None:
        reader = ExifReader()
        assert reader._decode_iptc_value("plain") == "plain"

    def test_read_returns_partial_on_corrupt_image(self, tmp_path: Path) -> None:
        bad = tmp_path / "not.jpg"
        bad.write_bytes(b"definitely not an image")
        reader = ExifReader(cache_dir=tmp_path / "cache")
        # Should not raise even on garbage input.
        result = reader.read(bad)
        assert isinstance(result, ExifData)

    def test_read_sample_fixture(self, tmp_path: Path) -> None:
        fixture = Path(__file__).parent / "fixtures" / "sample.jpg"
        reader = ExifReader(cache_dir=tmp_path / "cache")
        # Don't hit the network: stub the geocoder so reverse-geocoding is skipped.
        reader._geocoder = None
        reader._reverse = None
        result = reader.read(fixture)
        assert isinstance(result, ExifData)
