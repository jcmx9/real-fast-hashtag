"""EXIF data extraction from images."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image
from PIL.ExifTags import GPSTAGS, TAGS
from PIL.IptcImagePlugin import getiptcinfo

try:
    from geopy.exc import GeocoderServiceError, GeocoderTimedOut
    from geopy.geocoders import Nominatim

    GEOPY_AVAILABLE = True
except ImportError:
    GEOPY_AVAILABLE = False


@dataclass
class LocationInfo:
    """Geographical location information."""

    latitude: float
    longitude: float

    # English
    country_en: str | None = None
    region_en: str | None = None  # State/Province
    city_en: str | None = None
    district_en: str | None = None  # Neighborhood/Suburb

    # German
    country_de: str | None = None
    region_de: str | None = None
    city_de: str | None = None
    district_de: str | None = None

    # Hashtags
    location_tag: str | None = None  # City tag
    district_tag: str | None = None
    region_tag: str | None = None
    country_tag_en: str | None = None
    country_tag_de: str | None = None

    @property
    def city(self) -> str | None:
        """Alias for city_en for backwards compatibility."""
        return self.city_en

    @property
    def country(self) -> str | None:
        """Alias for country_en for backwards compatibility."""
        return self.country_en


@dataclass
class ExifData:
    """Extracted EXIF metadata."""

    date_taken: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens_model: str | None = None
    focal_length: str | None = None
    aperture: str | None = None
    iso: int | None = None
    shutter_speed: str | None = None
    location: LocationInfo | None = None

    # IPTC/XMP metadata
    title: str | None = None
    description: str | None = None
    keywords: list[str] = field(default_factory=list)

    @property
    def camera_display(self) -> str | None:
        """Return formatted camera name."""
        if self.camera_make and self.camera_model:
            # Avoid repetition like "Canon Canon EOS R5"
            if self.camera_model.startswith(self.camera_make):
                return self.camera_model
            return f"{self.camera_make} {self.camera_model}"
        return self.camera_model or self.camera_make

    @property
    def date_display(self) -> str | None:
        """Return formatted date."""
        if self.date_taken:
            return self.date_taken.strftime("%d.%m.%Y")
        return None


class ExifReader:
    """Extract EXIF metadata from images."""

    # Country name translations (German)
    COUNTRY_TRANSLATIONS = {
        "Germany": "Deutschland",
        "France": "Frankreich",
        "Italy": "Italien",
        "Spain": "Spanien",
        "United States": "USA",
        "United Kingdom": "Großbritannien",
        "Netherlands": "Niederlande",
        "Austria": "Österreich",
        "Switzerland": "Schweiz",
        "Belgium": "Belgien",
        "Portugal": "Portugal",
        "Greece": "Griechenland",
        "Poland": "Polen",
        "Czech Republic": "Tschechien",
        "Sweden": "Schweden",
        "Norway": "Norwegen",
        "Denmark": "Dänemark",
        "Finland": "Finnland",
        "Japan": "Japan",
        "China": "China",
        "Australia": "Australien",
        "Canada": "Kanada",
        "Brazil": "Brasilien",
        "Mexico": "Mexiko",
        "India": "Indien",
    }

    def __init__(self) -> None:
        """Initialize the EXIF reader."""
        self._geocoder: Nominatim | None = None

    @property
    def geocoder(self) -> Nominatim | None:
        """Lazy-initialize geocoder."""
        if self._geocoder is None and GEOPY_AVAILABLE:
            self._geocoder = Nominatim(user_agent="myhashtag-cli")
        return self._geocoder

    def read(self, image_path: str | Path) -> ExifData:
        """Read EXIF data from an image file.

        Args:
            image_path: Path to the image file.

        Returns:
            ExifData containing extracted metadata.
        """
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {path}")

        exif_data = ExifData()

        try:
            with Image.open(path) as img:
                exif = img._getexif()
                if exif is None:
                    return exif_data

                # Build labeled exif dictionary
                labeled = {}
                for tag_id, value in exif.items():
                    tag = TAGS.get(tag_id, tag_id)
                    labeled[tag] = value

                # Extract basic info
                exif_data.date_taken = self._parse_datetime(
                    labeled.get("DateTimeOriginal") or labeled.get("DateTime")
                )
                exif_data.camera_make = self._clean_string(labeled.get("Make"))
                exif_data.camera_model = self._clean_string(labeled.get("Model"))
                exif_data.lens_model = self._clean_string(labeled.get("LensModel"))
                exif_data.iso = labeled.get("ISOSpeedRatings")

                # Focal length
                if "FocalLength" in labeled:
                    fl = labeled["FocalLength"]
                    if hasattr(fl, "numerator"):
                        exif_data.focal_length = f"{fl.numerator / fl.denominator:.0f}mm"

                # Aperture
                if "FNumber" in labeled:
                    fn = labeled["FNumber"]
                    if hasattr(fn, "numerator"):
                        exif_data.aperture = f"f/{fn.numerator / fn.denominator:.1f}"

                # Shutter speed
                if "ExposureTime" in labeled:
                    et = labeled["ExposureTime"]
                    if hasattr(et, "numerator"):
                        if et.numerator == 1:
                            exif_data.shutter_speed = f"1/{et.denominator}s"
                        else:
                            exif_data.shutter_speed = f"{et.numerator / et.denominator:.1f}s"

                # GPS data
                if "GPSInfo" in labeled:
                    exif_data.location = self._parse_gps(labeled["GPSInfo"])

                # IPTC metadata
                self._extract_iptc(img, exif_data)

                # XMP metadata (fallback if IPTC not available)
                if not exif_data.title or not exif_data.description:
                    self._extract_xmp(img, exif_data)

        except Exception:
            # Return partial data on error
            pass

        return exif_data

    def _extract_iptc(self, img: Image.Image, exif_data: ExifData) -> None:
        """Extract IPTC metadata from image."""
        try:
            iptc = getiptcinfo(img)  # type: ignore[arg-type]
            if not iptc:
                return

            # IPTC codes: (2, 5) = Title/Object Name, (2, 120) = Caption/Description
            # (2, 25) = Keywords
            if (2, 5) in iptc:
                value = iptc[(2, 5)]
                if isinstance(value, (bytes, str)):
                    exif_data.title = self._decode_iptc_value(value)

            if (2, 120) in iptc:
                value = iptc[(2, 120)]
                if isinstance(value, (bytes, str)):
                    exif_data.description = self._decode_iptc_value(value)

            if (2, 25) in iptc:
                value = iptc[(2, 25)]
                # Keywords can be a list or single value
                if isinstance(value, list):
                    keywords = []
                    for v in value:
                        if isinstance(v, (bytes, str)):
                            decoded = self._decode_iptc_value(v)
                            if decoded:
                                keywords.append(decoded)
                    exif_data.keywords = keywords
                elif isinstance(value, (bytes, str)):
                    decoded = self._decode_iptc_value(value)
                    if decoded:
                        exif_data.keywords = [decoded]

        except Exception:
            pass

    def _decode_iptc_value(self, value: bytes | str) -> str | None:
        """Decode IPTC value to string."""
        if isinstance(value, bytes):
            # Try UTF-8 first, then latin-1
            try:
                return value.decode("utf-8").strip()
            except UnicodeDecodeError:
                return value.decode("latin-1", errors="ignore").strip()
        return str(value).strip() if value else None

    def _extract_xmp(self, img: Image.Image, exif_data: ExifData) -> None:
        """Extract XMP metadata from image as fallback."""
        try:
            # Get XMP data if available
            xmp_data = img.info.get("xmp")
            if not xmp_data:
                # Try to get from EXIF using getexif()
                exif = img.getexif()
                if exif and 700 in exif:  # XMP tag
                    xmp_data = exif[700]

            if not xmp_data:
                return

            if isinstance(xmp_data, bytes):
                xmp_str = xmp_data.decode("utf-8", errors="ignore")
            else:
                xmp_str = str(xmp_data)

            # Extract title (dc:title)
            if not exif_data.title:
                title_match = re.search(
                    r"<dc:title>.*?<rdf:Alt>.*?<rdf:li[^>]*>([^<]+)</rdf:li>",
                    xmp_str,
                    re.DOTALL,
                )
                if title_match:
                    exif_data.title = title_match.group(1).strip()

            # Extract description (dc:description)
            if not exif_data.description:
                desc_match = re.search(
                    r"<dc:description>.*?<rdf:Alt>.*?<rdf:li[^>]*>([^<]+)</rdf:li>",
                    xmp_str,
                    re.DOTALL,
                )
                if desc_match:
                    exif_data.description = desc_match.group(1).strip()

            # Extract keywords/subjects (dc:subject)
            if not exif_data.keywords:
                subject_match = re.search(
                    r"<dc:subject>.*?<rdf:Bag>(.*?)</rdf:Bag>",
                    xmp_str,
                    re.DOTALL,
                )
                if subject_match:
                    keywords = re.findall(r"<rdf:li>([^<]+)</rdf:li>", subject_match.group(1))
                    exif_data.keywords = [k.strip() for k in keywords if k.strip()]

        except Exception:
            pass

    def _parse_datetime(self, value: str | None) -> datetime | None:
        """Parse EXIF datetime string."""
        if not value:
            return None
        try:
            return datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            return None

    def _clean_string(self, value: str | bytes | None) -> str | None:
        """Clean EXIF string value."""
        if value is None:
            return None
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="ignore")
        return str(value).strip().rstrip("\x00")

    def _parse_gps(self, gps_info: dict) -> LocationInfo | None:
        """Parse GPS EXIF data and reverse geocode."""
        # Convert GPSInfo tags
        gps_data = {}
        for tag_id, value in gps_info.items():
            tag = GPSTAGS.get(tag_id, tag_id)
            gps_data[tag] = value

        # Extract coordinates
        lat = self._convert_to_degrees(gps_data.get("GPSLatitude"))
        lat_ref = gps_data.get("GPSLatitudeRef", "N")
        lon = self._convert_to_degrees(gps_data.get("GPSLongitude"))
        lon_ref = gps_data.get("GPSLongitudeRef", "E")

        if lat is None or lon is None:
            return None

        if lat_ref == "S":
            lat = -lat
        if lon_ref == "W":
            lon = -lon

        location = LocationInfo(latitude=lat, longitude=lon)

        # Reverse geocode in both languages
        if self.geocoder:
            try:
                # English
                result_en = self.geocoder.reverse(
                    f"{lat}, {lon}",
                    language="en",
                    timeout=10,
                    zoom=10,  # Stadt-Ebene statt Gebäude-Ebene
                )
                if result_en and result_en.raw.get("address"):
                    addr = result_en.raw["address"]
                    location.country_en = addr.get("country")
                    location.region_en = addr.get("state")
                    location.city_en = (
                        addr.get("city")
                        or addr.get("town")
                        or addr.get("village")
                        or addr.get("municipality")
                        or addr.get("county")  # Kreisfreie Städte (Bielefeld, Dortmund, etc.)
                    )
                    location.district_en = (
                        addr.get("suburb")
                        or addr.get("neighbourhood")
                        or addr.get("district")
                        or addr.get("quarter")
                    )

                # German
                result_de = self.geocoder.reverse(
                    f"{lat}, {lon}",
                    language="de",
                    timeout=10,
                    zoom=10,  # Stadt-Ebene statt Gebäude-Ebene
                )
                if result_de and result_de.raw.get("address"):
                    addr = result_de.raw["address"]
                    location.country_de = addr.get("country")
                    location.region_de = addr.get("state")
                    location.city_de = (
                        addr.get("city")
                        or addr.get("town")
                        or addr.get("village")
                        or addr.get("municipality")
                        or addr.get("county")  # Kreisfreie Städte (Bielefeld, Dortmund, etc.)
                    )
                    location.district_de = (
                        addr.get("suburb")
                        or addr.get("neighbourhood")
                        or addr.get("district")
                        or addr.get("quarter")
                    )

                # Generate hashtags
                if location.city_en:
                    location.location_tag = self._make_tag(location.city_en)
                if location.district_en:
                    location.district_tag = self._make_tag(location.district_en)
                if location.region_en:
                    location.region_tag = self._make_tag(location.region_en)
                if location.country_en:
                    location.country_tag_en = self._make_tag(location.country_en)
                if location.country_de:
                    location.country_tag_de = self._make_tag(location.country_de)

            except (GeocoderTimedOut, GeocoderServiceError):
                pass

        return location

    def _make_tag(self, text: str) -> str:
        """Convert text to hashtag format."""
        return "#" + text.lower().replace(" ", "").replace("-", "")

    def _convert_to_degrees(self, value: tuple | None) -> float | None:
        """Convert GPS coordinates to decimal degrees."""
        if not value or len(value) < 3:
            return None

        try:
            d = float(value[0])
            m = float(value[1])
            s = float(value[2])
            return d + (m / 60.0) + (s / 3600.0)
        except (TypeError, ValueError, ZeroDivisionError):
            return None
