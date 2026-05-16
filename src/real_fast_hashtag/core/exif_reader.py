"""EXIF data extraction from images."""

import json
import logging
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as DefusedET
from PIL import Image
from PIL.ExifTags import GPSTAGS, TAGS
from PIL.IptcImagePlugin import getiptcinfo

try:
    from geopy.exc import GeocoderServiceError, GeocoderTimedOut
    from geopy.extra.rate_limiter import RateLimiter
    from geopy.geocoders import Nominatim

    GEOPY_AVAILABLE = True
except ImportError:
    GEOPY_AVAILABLE = False

logger = logging.getLogger(__name__)

# PIL EXIF tag ID for GPSInfo IFD (used with Exif.get_ifd()).
GPS_IFD_TAG = 0x8825
# PIL EXIF tag ID for the Exif sub-IFD (Lens, Date, Focal, FNumber, ISO, …).
EXIF_IFD_TAG = 0x8769
# PIL EXIF tag ID for embedded XMP packet.
XMP_TAG = 700
# Minimum tuple length for a valid (deg, min, sec) GPS coordinate.
GPS_COORD_PARTS = 3
# Nominatim ToS: max 1 req/s. Use a small safety margin.
NOMINATIM_MIN_DELAY = 1.1
# Geocode cache TTL: 90 days. Cities don't move; a long TTL is fine.
GEOCODE_TTL_SECONDS = 90 * 24 * 3600
# Cache coordinates rounded to 4 decimals (~11 m precision).
GEOCODE_COORD_PRECISION = 4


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


class GeocodeCache:
    """SQLite-backed cache for Nominatim reverse-geocode responses."""

    def __init__(self, cache_dir: Path) -> None:
        self.path = cache_dir / "geocode.sqlite"
        cache_dir.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS geocode ("
                    "lat REAL, lon REAL, lang TEXT, address_json TEXT, ts INTEGER,"
                    "PRIMARY KEY (lat, lon, lang))"
                )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    @staticmethod
    def _key(lat: float, lon: float) -> tuple[float, float]:
        return (
            round(lat, GEOCODE_COORD_PRECISION),
            round(lon, GEOCODE_COORD_PRECISION),
        )

    def get(self, lat: float, lon: float, lang: str) -> dict[str, Any] | None:
        klat, klon = self._key(lat, lon)
        cutoff = int(time.time()) - GEOCODE_TTL_SECONDS
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT address_json FROM geocode WHERE lat=? AND lon=? AND lang=? AND ts>=?",
                (klat, klon, lang, cutoff),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        try:
            data: dict[str, Any] = json.loads(row[0])
        except json.JSONDecodeError:
            return None
        return data

    def set(self, lat: float, lon: float, lang: str, address: dict[str, Any]) -> None:
        klat, klon = self._key(lat, lon)
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    "INSERT OR REPLACE INTO geocode (lat, lon, lang, address_json, ts) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (klat, klon, lang, json.dumps(address), int(time.time())),
                )
        finally:
            conn.close()


class ExifReader:
    """Extract EXIF metadata from images."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        """Initialize the EXIF reader.

        Args:
            cache_dir: Directory for the geocode cache. Defaults to
                `~/.cache/rfhashtag`.
        """
        self._geocoder: Nominatim | None = None
        self._reverse: Callable[..., Any] | None = None
        self._cache_dir = cache_dir or (Path.home() / ".cache" / "rfhashtag")
        self._cache: GeocodeCache | None = None

    @property
    def geocoder(self) -> Nominatim | None:
        """Lazy-initialize geocoder + rate limiter."""
        if self._geocoder is None and GEOPY_AVAILABLE:
            self._geocoder = Nominatim(user_agent="rfhashtag-cli")
            self._reverse = RateLimiter(
                self._geocoder.reverse, min_delay_seconds=NOMINATIM_MIN_DELAY
            )
        return self._geocoder

    @property
    def cache(self) -> GeocodeCache:
        """Lazy-initialize the on-disk geocode cache."""
        if self._cache is None:
            self._cache = GeocodeCache(self._cache_dir)
        return self._cache

    def read(self, image_path: str | Path) -> ExifData:
        """Read EXIF data from an image file.

        Args:
            image_path: Path to the image file.

        Returns:
            ExifData containing extracted metadata. Errors during parsing
            are logged at debug level and yield partial data rather than
            raising — only a missing file raises.
        """
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {path}")

        exif_data = ExifData()

        try:
            with Image.open(path) as img:
                exif = img.getexif()

                # Build labeled exif dictionary. getexif() returns only the
                # main IFD; lens/date/aperture/iso etc. live in the Exif
                # sub-IFD (0x8769) and have to be merged in explicitly.
                # IPTC and XMP are independent of EXIF and run regardless.
                labeled: dict[Any, Any] = {}
                if exif:
                    exif_sub = exif.get_ifd(EXIF_IFD_TAG)
                    for tag_id, value in {**dict(exif), **dict(exif_sub)}.items():
                        tag = TAGS.get(tag_id, tag_id)
                        labeled[tag] = value

                exif_data.date_taken = self._parse_datetime(
                    labeled.get("DateTimeOriginal") or labeled.get("DateTime")
                )
                exif_data.camera_make = self._clean_string(labeled.get("Make"))
                exif_data.camera_model = self._clean_string(labeled.get("Model"))
                exif_data.lens_model = self._clean_string(labeled.get("LensModel"))
                exif_data.iso = labeled.get("ISOSpeedRatings")

                if "FocalLength" in labeled:
                    fl = labeled["FocalLength"]
                    if hasattr(fl, "numerator"):
                        exif_data.focal_length = f"{fl.numerator / fl.denominator:.0f}mm"

                if "FNumber" in labeled:
                    fn = labeled["FNumber"]
                    if hasattr(fn, "numerator"):
                        exif_data.aperture = f"f/{fn.numerator / fn.denominator:.1f}"

                if "ExposureTime" in labeled:
                    et = labeled["ExposureTime"]
                    if hasattr(et, "numerator"):
                        if et.numerator == 1:
                            exif_data.shutter_speed = f"1/{et.denominator}s"
                        else:
                            exif_data.shutter_speed = f"{et.numerator / et.denominator:.1f}s"

                # GPS sits in its own IFD; getexif() does not auto-expand it.
                gps_ifd = exif.get_ifd(GPS_IFD_TAG)
                if gps_ifd:
                    exif_data.location = self._parse_gps(gps_ifd)

                self._extract_iptc(img, exif_data)

                if not exif_data.title or not exif_data.description:
                    self._extract_xmp(img, exif_data)

        except (OSError, ValueError, AttributeError):
            logger.debug("Failed to read EXIF from %s", path, exc_info=True)

        return exif_data

    def _extract_iptc(self, img: Image.Image, exif_data: ExifData) -> None:
        """Extract IPTC metadata from image."""
        try:
            # Pillow's getiptcinfo accepts ImageFile, type stubs are narrower than runtime.
            iptc = getiptcinfo(img)  # type: ignore[arg-type]
            if not iptc:
                return

            # IPTC codes: (2, 5) = Title/Object Name, (2, 120) = Caption/Description,
            # (2, 25) = Keywords
            if (2, 5) in iptc:
                value = iptc[(2, 5)]
                if isinstance(value, bytes | str):
                    exif_data.title = self._decode_iptc_value(value)

            if (2, 120) in iptc:
                value = iptc[(2, 120)]
                if isinstance(value, bytes | str):
                    exif_data.description = self._decode_iptc_value(value)

            if (2, 25) in iptc:
                value = iptc[(2, 25)]
                if isinstance(value, list):
                    keywords = []
                    for v in value:
                        if isinstance(v, bytes | str):
                            decoded = self._decode_iptc_value(v)
                            if decoded:
                                keywords.append(decoded)
                    exif_data.keywords = keywords
                elif isinstance(value, bytes | str):
                    decoded = self._decode_iptc_value(value)
                    if decoded:
                        exif_data.keywords = [decoded]

        except (OSError, KeyError, UnicodeDecodeError):
            logger.debug("Failed to extract IPTC", exc_info=True)

    def _decode_iptc_value(self, value: bytes | str) -> str | None:
        """Decode IPTC value to string."""
        if isinstance(value, bytes):
            try:
                return value.decode("utf-8").strip()
            except UnicodeDecodeError:
                return value.decode("latin-1", errors="ignore").strip()
        return str(value).strip() if value else None

    def _extract_xmp(self, img: Image.Image, exif_data: ExifData) -> None:
        """Extract XMP metadata from image as fallback.

        Parses the embedded XMP packet via defusedxml, which hardens
        against XXE / billion-laughs / external-entity attacks that the
        stdlib `xml.etree` does not protect against.
        """
        try:
            xmp_data = img.info.get("xmp")
            if not xmp_data:
                exif = img.getexif()
                if exif and XMP_TAG in exif:
                    xmp_data = exif[XMP_TAG]

            if not xmp_data:
                return

            xmp_bytes = (
                xmp_data
                if isinstance(xmp_data, bytes)
                else str(xmp_data).encode("utf-8", errors="ignore")
            )

            try:
                root = DefusedET.fromstring(xmp_bytes)
            except DefusedET.ParseError:
                logger.debug("XMP packet is not well-formed XML", exc_info=True)
                return

            if not exif_data.title:
                exif_data.title = self._xmp_lang_alt(root, "title")
            if not exif_data.description:
                exif_data.description = self._xmp_lang_alt(root, "description")
            if not exif_data.keywords:
                exif_data.keywords = self._xmp_bag(root, "subject")

        except (UnicodeDecodeError, AttributeError):
            logger.debug("Failed to extract XMP", exc_info=True)

    @staticmethod
    def _xmp_lang_alt(root: Element, local_name: str) -> str | None:
        """Read a Dublin Core ``rdf:Alt`` value (e.g. dc:title, dc:description)."""
        ns = {
            "dc": "http://purl.org/dc/elements/1.1/",
            "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        }
        node = root.find(f".//dc:{local_name}/rdf:Alt/rdf:li", ns)
        if node is None or node.text is None:
            return None
        return node.text.strip() or None

    @staticmethod
    def _xmp_bag(root: Element, local_name: str) -> list[str]:
        """Read a Dublin Core ``rdf:Bag`` list (e.g. dc:subject)."""
        ns = {
            "dc": "http://purl.org/dc/elements/1.1/",
            "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        }
        items = root.findall(f".//dc:{local_name}/rdf:Bag/rdf:li", ns)
        return [item.text.strip() for item in items if item.text and item.text.strip()]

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

    def _parse_gps(self, gps_info: dict[Any, Any]) -> LocationInfo | None:
        """Parse GPS EXIF data and reverse geocode."""
        gps_data = {}
        for tag_id, value in gps_info.items():
            tag = GPSTAGS.get(tag_id, tag_id)
            gps_data[tag] = value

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

        if self.geocoder:
            for lang in ("en", "de"):
                address = self._reverse_geocode(lat, lon, lang)
                if address:
                    self._populate_from_address(location, address, lang=lang)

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

        return location

    def _reverse_geocode(self, lat: float, lon: float, lang: str) -> dict[str, Any] | None:
        """Reverse-geocode `(lat, lon)` in `lang`, cached on disk."""
        cached = self.cache.get(lat, lon, lang)
        if cached is not None:
            return cached

        if self._reverse is None:
            return None

        try:
            # Zoom 10 = city level, not building level.
            result = self._reverse(f"{lat}, {lon}", language=lang, timeout=10, zoom=10)
        except (GeocoderTimedOut, GeocoderServiceError):
            logger.debug("Geocoder failed for %s,%s lang=%s", lat, lon, lang, exc_info=True)
            return None

        if not result or not result.raw.get("address"):
            return None

        address: dict[str, Any] = result.raw["address"]
        self.cache.set(lat, lon, lang, address)
        return address

    @staticmethod
    def _populate_from_address(location: LocationInfo, addr: dict[str, Any], *, lang: str) -> None:
        """Fill localized fields on `location` from a Nominatim address dict."""
        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("municipality")
            or addr.get("county")  # Kreisfreie Städte (Bielefeld, Dortmund, etc.)
        )
        district = (
            addr.get("suburb")
            or addr.get("neighbourhood")
            or addr.get("district")
            or addr.get("quarter")
        )
        if lang == "en":
            location.country_en = addr.get("country")
            location.region_en = addr.get("state")
            location.city_en = city
            location.district_en = district
        else:
            location.country_de = addr.get("country")
            location.region_de = addr.get("state")
            location.city_de = city
            location.district_de = district

    def _make_tag(self, text: str) -> str:
        """Convert text to hashtag format."""
        return "#" + text.lower().replace(" ", "").replace("-", "")

    def _convert_to_degrees(self, value: tuple[Any, ...] | None) -> float | None:
        """Convert GPS coordinates to decimal degrees."""
        if not value or len(value) < GPS_COORD_PARTS:
            return None

        try:
            d = float(value[0])
            m = float(value[1])
            s = float(value[2])
            return d + (m / 60.0) + (s / 3600.0)
        except (TypeError, ValueError, ZeroDivisionError):
            return None
