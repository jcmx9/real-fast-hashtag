"""Image analysis using Claude Vision API - generates all content from image."""

import base64
import io
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, TypedDict, cast

from anthropic import (
    Anthropic,
    APIConnectionError,
    APIStatusError,
    AuthenticationError,
    BadRequestError,
)
from PIL import Image
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from real_fast_hashtag.config import Settings
from real_fast_hashtag.core.exif_reader import ExifData, ExifReader
from real_fast_hashtag.exceptions import AnalysisError

logger = logging.getLogger(__name__)

# Max image size for API (5MB with some buffer)
MAX_IMAGE_BYTES = 4_500_000
# JPEG quality knobs for the progressive shrinker.
MIN_QUALITY = 60
MIN_DIMENSION = 800

TOOL_NAME = "emit_hashtag_analysis"


class AIResult(TypedDict, total=False):
    """Structured output returned by the AI tool call."""

    title_en: str
    title_de: str
    desc_en: str
    desc_de: str
    caption_en: list[str]
    caption_de: list[str]
    comment_en: list[str]
    comment_de: list[str]
    location_en: str
    location_de: str


_TOOL_SCHEMA: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Emit the bilingual Instagram analysis for a single photograph: "
        "titles, descriptions, hashtag sets, and a city/country location guess."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title_en": {
                "type": "string",
                "description": (
                    "2-5 word factual title in English. Name landmarks/artworks/"
                    "objects explicitly. No poetry, no location."
                ),
            },
            "title_de": {"type": "string", "description": "Same title in German."},
            "desc_en": {
                "type": "string",
                "description": "One short factual sentence in English.",
            },
            "desc_de": {"type": "string", "description": "Same sentence in German."},
            "caption_en": {
                "type": "array",
                "items": {"type": "string"},
                "description": "3-5 subtle hashtags for the caption (English).",
            },
            "caption_de": {
                "type": "array",
                "items": {"type": "string"},
                "description": "3-5 subtle hashtags for the caption (German).",
            },
            "comment_en": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "20-25 reach-focused hashtags for the first comment "
                    "(English), including camera/community tags."
                ),
            },
            "comment_de": {
                "type": "array",
                "items": {"type": "string"},
                "description": "10-15 German hashtags for the first comment.",
            },
            "location_en": {
                "type": "string",
                "description": "City, Country in English. Empty string if unknown.",
            },
            "location_de": {
                "type": "string",
                "description": "City, Country in German. Empty string if unknown.",
            },
        },
        "required": [
            "title_en",
            "title_de",
            "desc_en",
            "desc_de",
            "caption_en",
            "caption_de",
            "comment_en",
            "comment_de",
            "location_en",
            "location_de",
        ],
    },
}

_STATIC_INSTRUCTIONS = """Analyze the photograph the user supplies and emit \
the bilingual Instagram analysis via the `emit_hashtag_analysis` tool. \
Identify the specific subject — landmarks, artworks, objects, animals — by \
name when possible. Translate titles and descriptions into proper German \
rather than mirroring English. For locations, recognize landmarks, \
architecture, signage language, and landscape cues; only return an empty \
string when truly impossible to guess. For hashtags: caption tags should \
be subtle and on-topic; comment tags should mix popular and niche \
photography-community tags, plus camera/brand tags appropriate to the \
EXIF camera. Never include location words in titles — location is added \
separately."""


@dataclass
class ImageAnalysisResult:
    """Complete result of image analysis."""

    # EXIF data
    exif: ExifData | None = None

    # AI-generated titles and descriptions
    title_en: str | None = None
    title_de: str | None = None
    description_en: str | None = None
    description_de: str | None = None

    # AI-generated hashtags
    caption_en: list[str] = field(default_factory=list)
    caption_de: list[str] = field(default_factory=list)
    comment_en: list[str] = field(default_factory=list)
    comment_de: list[str] = field(default_factory=list)

    # AI-detected location (from image content)
    location_en: str | None = None
    location_de: str | None = None

    # Location tags
    location_tag: str | None = None
    country_tag_en: str | None = None
    country_tag_de: str | None = None


class ImageAnalyzer:
    """Analyze images and generate all content using Claude Vision."""

    SUPPORTED_FORMATS: ClassVar[set[str]] = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize the image analyzer.

        Args:
            settings: Optional pre-built Settings instance. If omitted,
                Settings() is loaded from env/.env.

        Raises:
            ConfigError: If no API key is configured.
        """
        self.settings = settings or Settings()
        api_key = self.settings.require_api_key()
        self.client = Anthropic(api_key=api_key)
        self.exif_reader = ExifReader()

    def analyze(
        self, image_path: str | Path, user_context: str | None = None
    ) -> ImageAnalysisResult:
        """Analyze an image and generate all content.

        Args:
            image_path: Path to the image file.
            user_context: Optional user-provided context (enriched with web search).

        Returns:
            ImageAnalysisResult with all generated content.

        Raises:
            FileNotFoundError: If image file doesn't exist.
            ValueError: If image format is not supported.
            AnalysisError: If the API call fails after retries.
        """
        path = Path(image_path)
        result = ImageAnalysisResult()

        if not path.exists():
            raise FileNotFoundError(f"Image not found: {path}")

        if path.suffix.lower() not in self.SUPPORTED_FORMATS:
            raise ValueError(
                f"Unsupported image format: {path.suffix}. "
                f"Supported: {', '.join(self.SUPPORTED_FORMATS)}"
            )

        result.exif = self.exif_reader.read(path)
        exif_context = self._build_exif_context(result.exif)
        ai_result = self._analyze_with_ai(path, exif_context, user_context)

        result.title_en = ai_result.get("title_en") or None
        result.title_de = ai_result.get("title_de") or None
        result.description_en = ai_result.get("desc_en") or None
        result.description_de = ai_result.get("desc_de") or None
        result.caption_en = list(ai_result.get("caption_en", []))
        result.caption_de = list(ai_result.get("caption_de", []))
        result.comment_en = list(ai_result.get("comment_en", []))
        result.comment_de = list(ai_result.get("comment_de", []))
        result.location_en = self._clean_location(ai_result.get("location_en"))
        result.location_de = self._clean_location(ai_result.get("location_de"))

        self._set_location_tags(result)
        return result

    @staticmethod
    def _clean_location(value: str | None) -> str | None:
        if not value:
            return None
        stripped = value.strip()
        if not stripped or stripped.lower() in ("unknown", "unbekannt"):
            return None
        return stripped

    def _build_exif_context(self, exif: ExifData | None) -> str:
        """Build context string from EXIF data for the AI prompt."""
        if not exif:
            return ""

        parts = []
        if exif.camera_display:
            parts.append(f"Camera: {exif.camera_display}")
        if exif.date_taken:
            parts.append(f"Date: {exif.date_taken.strftime('%Y-%m-%d')}")
        if exif.location and exif.location.city:
            loc = exif.location
            parts.append(f"GPS Location: {loc.city}, {loc.country}")

        if exif.title:
            parts.append(f"Embedded Title: {exif.title}")
        if exif.description:
            parts.append(f"Embedded Description: {exif.description}")
        if exif.keywords:
            parts.append(f"Embedded Keywords: {', '.join(exif.keywords)}")

        if parts:
            return "Image Metadata:\n" + "\n".join(parts)
        return ""

    def _set_location_tags(self, result: ImageAnalysisResult) -> None:
        """Set location tags from EXIF or AI detection."""
        if result.exif and result.exif.location and result.exif.location.city:
            loc = result.exif.location
            result.location_tag = loc.location_tag
            if loc.country:
                result.country_tag_en = f"#{loc.country.lower().replace(' ', '')}"
            if loc.country_de:
                result.country_tag_de = f"#{loc.country_de.lower().replace(' ', '')}"
        elif result.location_en:
            parts = result.location_en.split(",")
            if parts:
                city = parts[0].strip()
                result.location_tag = f"#{city.lower().replace(' ', '').replace('-', '')}"
            if len(parts) > 1:
                country = parts[1].strip()
                result.country_tag_en = f"#{country.lower().replace(' ', '')}"

        if not result.country_tag_de and result.location_de:
            parts = result.location_de.split(",")
            if len(parts) > 1:
                country_de = parts[1].strip()
                result.country_tag_de = f"#{country_de.lower().replace(' ', '')}"

    def _prepare_image(self, path: Path) -> tuple[str, str]:
        """Prepare image for API (resize if needed).

        Returns:
            Tuple of (base64_data, media_type)
        """
        image_bytes = path.read_bytes()

        if len(image_bytes) <= MAX_IMAGE_BYTES:
            return (
                base64.standard_b64encode(image_bytes).decode("utf-8"),
                self._get_media_type(path.suffix.lower()),
            )

        with Image.open(path) as opened:
            img = opened.convert("RGB") if opened.mode in ("RGBA", "P") else opened

            quality = 85
            max_dimension = 2048

            while True:
                if max(img.size) > max_dimension:
                    ratio = max_dimension / max(img.size)
                    new_size = (int(img.size[0] * ratio), int(img.size[1] * ratio))
                    resized = img.resize(new_size, Image.Resampling.LANCZOS)
                else:
                    resized = img

                buffer = io.BytesIO()
                resized.save(buffer, format="JPEG", quality=quality, optimize=True)
                compressed = buffer.getvalue()

                if len(compressed) <= MAX_IMAGE_BYTES:
                    return (
                        base64.standard_b64encode(compressed).decode("utf-8"),
                        "image/jpeg",
                    )

                if quality > MIN_QUALITY:
                    quality -= 10
                else:
                    max_dimension = int(max_dimension * 0.8)

                if max_dimension < MIN_DIMENSION:
                    return (
                        base64.standard_b64encode(compressed).decode("utf-8"),
                        "image/jpeg",
                    )

    def _analyze_with_ai(
        self, path: Path, exif_context: str, user_context: str | None = None
    ) -> AIResult:
        """Perform AI analysis on the image via a forced tool call."""
        image_data, media_type = self._prepare_image(path)
        dynamic_text = self._build_dynamic_prompt(exif_context, user_context)

        # System prompt + tool schema are static across requests, so they
        # get cache_control. The image and dynamic context vary per call.
        system: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": _STATIC_INSTRUCTIONS,
                "cache_control": {"type": "ephemeral"},
            }
        ]
        user_content: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": image_data,
                },
            },
        ]
        if dynamic_text:
            user_content.append({"type": "text", "text": dynamic_text})

        try:
            response = self._invoke_model(system, user_content)
        except (AuthenticationError, BadRequestError) as e:
            raise AnalysisError(f"API rejected the request: {e}") from e
        except APIStatusError as e:
            raise AnalysisError(f"API call failed after retries: {e}") from e
        except APIConnectionError as e:
            raise AnalysisError(f"API connection failed after retries: {e}") from e

        for block in response.content:
            if getattr(block, "type", None) == "tool_use" and block.name == TOOL_NAME:
                return cast(AIResult, block.input)

        raise AnalysisError("Model did not return the expected tool call.")

    @retry(
        retry=retry_if_exception_type((APIConnectionError, APIStatusError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def _invoke_model(
        self,
        system: list[dict[str, Any]],
        user_content: list[dict[str, Any]],
    ) -> Any:
        """Wrap the SDK call with retry on transient errors."""
        return self.client.messages.create(
            model=self.settings.anthropic_model,
            max_tokens=self.settings.max_tokens,
            system=cast(Any, system),
            tools=cast(Any, [_TOOL_SCHEMA]),
            tool_choice=cast(Any, {"type": "tool", "name": TOOL_NAME}),
            messages=cast(Any, [{"role": "user", "content": user_content}]),
        )

    def _build_dynamic_prompt(self, exif_context: str, user_context: str | None = None) -> str:
        """Build the per-request context block (image metadata + user hints)."""
        parts = []
        if exif_context:
            parts.append(exif_context)
        if user_context:
            parts.append("User-provided context about this image:\n" + user_context)
        return "\n\n".join(parts)

    @staticmethod
    def _get_media_type(suffix: str) -> str:
        """Get MIME type for image suffix."""
        types = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }
        return types.get(suffix, "image/jpeg")
