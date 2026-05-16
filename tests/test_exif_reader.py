"""Tests for the EXIF reader module."""

from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import piexif
import pytest

from real_fast_hashtag.core.exif_reader import ExifData, ExifReader, LocationInfo
from tests._metadata_factory import make_jpeg, xmp_packet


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


class TestReadFullMetadata:
    """End-to-end EXIF parsing through a programmatically-built JPEG."""

    def test_reads_camera_and_exposure_fields(self, tmp_path: Path) -> None:
        path = make_jpeg(
            tmp_path / "shot.jpg",
            zeroth={
                piexif.ImageIFD.Make: b"Leica",
                piexif.ImageIFD.Model: b"Q3",
            },
            exif_ifd={
                piexif.ExifIFD.LensModel: "Summilux 28mm",
                piexif.ExifIFD.DateTimeOriginal: b"2024:11:02 12:39:26",
                piexif.ExifIFD.FocalLength: (28, 1),
                piexif.ExifIFD.FNumber: (17, 10),
                piexif.ExifIFD.ExposureTime: (1, 250),
                piexif.ExifIFD.ISOSpeedRatings: 400,
            },
        )
        reader = ExifReader(cache_dir=tmp_path / "cache")
        result = reader.read(path)

        assert result.camera_make == "Leica"
        assert result.camera_model == "Q3"
        assert result.camera_display == "Leica Q3"
        assert result.lens_model == "Summilux 28mm"
        assert result.date_taken == datetime(2024, 11, 2, 12, 39, 26)
        assert result.iso == 400
        assert result.focal_length is not None and "28" in result.focal_length
        assert result.aperture is not None and "1.7" in result.aperture
        assert result.shutter_speed == "1/250s"

    def test_reads_gps_with_mocked_geocoder(self, tmp_path: Path) -> None:
        # Cologne: 50°56'15"N, 6°57'37"E
        path = make_jpeg(
            tmp_path / "gps.jpg",
            gps={
                piexif.GPSIFD.GPSLatitudeRef: b"N",
                piexif.GPSIFD.GPSLatitude: ((50, 1), (56, 1), (15, 1)),
                piexif.GPSIFD.GPSLongitudeRef: b"E",
                piexif.GPSIFD.GPSLongitude: ((6, 1), (57, 1), (37, 1)),
            },
        )
        reader = ExifReader(cache_dir=tmp_path / "cache")
        # Inject a fake rate-limited reverse callable.
        fake_result = MagicMock()
        fake_result.raw = {
            "address": {
                "city": "Cologne",
                "country": "Germany",
                "state": "North Rhine-Westphalia",
                "suburb": "Altstadt-Nord",
            }
        }
        reader._geocoder = MagicMock()
        reader._reverse = MagicMock(return_value=fake_result)

        result = reader.read(path)
        assert result.location is not None
        assert abs(result.location.latitude - 50.9375) < 1e-3
        assert result.location.city_en == "Cologne"
        assert result.location.country_en == "Germany"
        assert result.location.location_tag == "#cologne"
        assert result.location.country_tag_en == "#germany"
        # Two reverse calls (en + de), both cached on disk afterwards.
        assert reader._reverse.call_count == 2
        # Second read of the same image should hit the cache, not the network.
        reader._reverse.reset_mock()
        reader.read(path)
        assert reader._reverse.call_count == 0


class TestXMPParsing:
    """defusedxml-based XMP path."""

    def test_reads_xmp_dublin_core(self, tmp_path: Path) -> None:
        xmp = xmp_packet(
            title="Sunset Over Cologne",
            description="The Rhine at dusk.",
            subjects=["rhine", "sunset", "cologne"],
        )
        path = make_jpeg(tmp_path / "xmp.jpg", xmp=xmp)
        reader = ExifReader(cache_dir=tmp_path / "cache")
        result = reader.read(path)
        assert result.title == "Sunset Over Cologne"
        assert result.description == "The Rhine at dusk."
        assert result.keywords == ["rhine", "sunset", "cologne"]

    def test_malformed_xmp_does_not_raise(self, tmp_path: Path) -> None:
        path = make_jpeg(
            tmp_path / "bad.jpg",
            xmp=b"<not really xml",
        )
        reader = ExifReader(cache_dir=tmp_path / "cache")
        # Should yield ExifData without title/description and without crashing.
        result = reader.read(path)
        assert result.title is None
        assert result.description is None
        assert result.keywords == []
