"""Image analysis using Claude Vision API - generates all content from image."""

import base64
import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, cast

from anthropic import Anthropic, APIConnectionError, AuthenticationError
from anthropic.types import MessageParam
from PIL import Image

from myhashtag.core.exif_reader import ExifData, ExifReader

# Max image size for API (5MB with some buffer)
MAX_IMAGE_BYTES = 4_500_000
# JPEG quality knobs for the progressive shrinker.
MIN_QUALITY = 60
MIN_DIMENSION = 800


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
    caption_en: list[str] = field(default_factory=list)  # Subtle tags for caption
    caption_de: list[str] = field(default_factory=list)
    comment_en: list[str] = field(default_factory=list)  # Reach tags for first comment
    comment_de: list[str] = field(default_factory=list)

    # AI-detected location (from image content)
    location_en: str | None = None  # e.g., "Paris, France"
    location_de: str | None = None  # e.g., "Paris, Frankreich"

    # Location tags
    location_tag: str | None = None
    country_tag_en: str | None = None
    country_tag_de: str | None = None


class ImageAnalyzer:
    """Analyze images and generate all content using Claude Vision."""

    SUPPORTED_FORMATS: ClassVar[set[str]] = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

    def __init__(self, api_key: str | None = None) -> None:
        """Initialize the image analyzer.

        Args:
            api_key: Anthropic API key. If None, reads from ANTHROPIC_API_KEY env var.

        Raises:
            ValueError: If no API key is available.
        """
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError(
                "No API key provided. Set ANTHROPIC_API_KEY environment variable "
                "or pass api_key parameter."
            )
        self.client = Anthropic(api_key=self.api_key)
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
            RuntimeError: If API call fails.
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

        # Read EXIF data
        result.exif = self.exif_reader.read(path)

        # Build context from EXIF for better AI analysis
        exif_context = self._build_exif_context(result.exif)

        # AI analysis
        ai_result = self._analyze_with_ai(path, exif_context, user_context)

        # Populate result
        result.title_en = ai_result.get("title_en")
        result.title_de = ai_result.get("title_de")
        result.description_en = ai_result.get("desc_en")
        result.description_de = ai_result.get("desc_de")
        result.caption_en = ai_result.get("caption_en", [])
        result.caption_de = ai_result.get("caption_de", [])
        result.comment_en = ai_result.get("comment_en", [])
        result.comment_de = ai_result.get("comment_de", [])
        result.location_en = ai_result.get("location_en")
        result.location_de = ai_result.get("location_de")

        # Set location tags from EXIF GPS or AI detection
        self._set_location_tags(result)

        return result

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

        # IPTC/XMP metadata
        if exif.title:
            parts.append(f"Embedded Title: {exif.title}")
        if exif.description:
            parts.append(f"Embedded Description: {exif.description}")
        if exif.keywords:
            parts.append(f"Embedded Keywords: {', '.join(exif.keywords)}")

        if parts:
            return "\n\nImage Metadata:\n" + "\n".join(parts)
        return ""

    def _set_location_tags(self, result: ImageAnalysisResult) -> None:
        """Set location tags from EXIF or AI detection."""
        # Prefer EXIF GPS location
        if result.exif and result.exif.location and result.exif.location.city:
            loc = result.exif.location
            result.location_tag = loc.location_tag
            if loc.country:
                result.country_tag_en = f"#{loc.country.lower().replace(' ', '')}"
            if loc.country_de:
                result.country_tag_de = f"#{loc.country_de.lower().replace(' ', '')}"
        # Fallback to AI-detected location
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

        # If small enough, use original
        if len(image_bytes) <= MAX_IMAGE_BYTES:
            return (
                base64.standard_b64encode(image_bytes).decode("utf-8"),
                self._get_media_type(path.suffix.lower()),
            )

        # Resize image to fit within limit
        with Image.open(path) as opened:
            # Convert to RGB if necessary (for PNG with alpha)
            img = opened.convert("RGB") if opened.mode in ("RGBA", "P") else opened

            # Progressively reduce size until under limit
            quality = 85
            max_dimension = 2048

            while True:
                # Resize if too large
                if max(img.size) > max_dimension:
                    ratio = max_dimension / max(img.size)
                    new_size = (int(img.size[0] * ratio), int(img.size[1] * ratio))
                    resized = img.resize(new_size, Image.Resampling.LANCZOS)
                else:
                    resized = img

                # Compress to JPEG
                buffer = io.BytesIO()
                resized.save(buffer, format="JPEG", quality=quality, optimize=True)
                compressed = buffer.getvalue()

                if len(compressed) <= MAX_IMAGE_BYTES:
                    return (
                        base64.standard_b64encode(compressed).decode("utf-8"),
                        "image/jpeg",
                    )

                # Reduce quality or size for next iteration
                if quality > MIN_QUALITY:
                    quality -= 10
                else:
                    max_dimension = int(max_dimension * 0.8)

                if max_dimension < MIN_DIMENSION:
                    # Give up and return what we have
                    return (
                        base64.standard_b64encode(compressed).decode("utf-8"),
                        "image/jpeg",
                    )

    def _analyze_with_ai(
        self, path: Path, exif_context: str, user_context: str | None = None
    ) -> dict[str, Any]:
        """Perform AI analysis on the image."""
        image_data, media_type = self._prepare_image(path)

        prompt = self._build_prompt(exif_context, user_context)

        messages: list[MessageParam] = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": cast(Any, media_type),
                            "data": image_data,
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    },
                ],
            }
        ]

        try:
            response = self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=1024,
                messages=messages,
            )
        except AuthenticationError as e:
            raise RuntimeError(f"API authentication failed: {e}") from e
        except APIConnectionError as e:
            raise RuntimeError(f"API connection failed: {e}") from e

        content = response.content[0]
        if content.type != "text":
            raise RuntimeError("Unexpected response type from API")

        return self._parse_response(content.text)

    def _build_prompt(self, exif_context: str, user_context: str | None = None) -> str:
        """Build the analysis prompt."""
        user_context_section = ""
        if user_context:
            user_context_section = f"""

User-provided context about this image:
{user_context}

Use this context to improve your analysis. The user may have provided:
- Location names (use these to identify the place shown)
- Subject/landmark names (use these for accurate titles)
- Additional details about what's in the image
"""

        return f"""Analyze this photograph and generate Instagram hashtags and content.
{exif_context}{user_context_section}

Generate the following (use the exact format shown):

1. TITLE_EN: A clear, concise title (2-5 words, factual, NO poetry/drama)
   - IMPORTANT: Identify the specific subject/motif in the image!
   - For landmarks: Use exact names (e.g., "Eiffel Tower", "Cologne Cathedral")
   - For artworks: Name them (e.g., "Antwerp Altar", "Mona Lisa")
   - For objects: Be specific (e.g., "Vintage Porsche 911", "Steam Locomotive")
   - Good: "Eiffel Tower", "Semperoper Dresden", "Red Fox Portrait"
   - Bad: "Whispers of the Sea", "Dancing Light", "Beautiful Building"
   - Do NOT include location in title (location is added separately)
2. TITLE_DE: Same title in German (e.g., "Eiffelturm", "Semperoper")
   - Translate the title to German where possible
   - Do NOT include location in title (location is added separately)

3. DESC_EN: One short, factual sentence (English, no flowery language)
4. DESC_DE: Same description in German (proper German translation, not identical)

5. CAPTION_EN: 3-5 subtle hashtags for the Instagram caption (English)
   - Clean, simple tags
   - Example: #harbor #maritime #shiplife

6. CAPTION_DE: 3-5 similar tags in German
   - Example: #hafen #schifffahrt #nordsee

7. COMMENT_EN: 20-25 hashtags for the first comment (English)
   Include:
   - Camera/brand tags: Use currently popular community tags for the camera from EXIF
     (you know which hashtags are trending for each camera brand/model)
   - Theme tags relevant to the image content
   - Style tags if applicable (bnw, minimal, moody, etc.)
   - Photography community tags
   - Mix popular tags with niche tags for optimal reach

8. COMMENT_DE: 10-15 German hashtags
   - Include German photography communities
   - Example: #fotografie #fotografieren #fotodestages

9. LOCATION_EN: City, Country - ALWAYS try to identify! (only "unknown" if truly impossible)
   - Recognize landmarks: Eiffel Tower → Paris, France
   - Recognize buildings: Semperoper → Dresden, Germany
   - Recognize artworks: If you name a specific altar/painting, you know where it is!
   - Recognize architecture style + language on signs → deduce country/region
   - Recognize landscapes: Alps, coastal features, vegetation types
   - Be confident! If you identified a specific landmark in the title, you MUST know its location
10. LOCATION_DE: Same in German (e.g., "Paris, Frankreich" or "Dresden, Deutschland")

Format EXACTLY like this:
TITLE_EN: Your Title
TITLE_DE: Dein Titel
DESC_EN: Description.
DESC_DE: Beschreibung.
CAPTION_EN: #tag1 #tag2 #tag3
CAPTION_DE: #tag1 #tag2 #tag3
COMMENT_EN: #tag1 #tag2 ... (one line)
COMMENT_DE: #tag1 #tag2 ... (one line)
LOCATION_EN: City, Country
LOCATION_DE: Stadt, Land
"""

    def _parse_response(self, text: str) -> dict[str, Any]:
        """Parse the structured AI response."""
        result: dict[str, Any] = {
            "title_en": None,
            "title_de": None,
            "desc_en": None,
            "desc_de": None,
            "caption_en": [],
            "caption_de": [],
            "comment_en": [],
            "comment_de": [],
            "location_en": None,
            "location_de": None,
        }

        for raw_line in text.strip().split("\n"):
            line = raw_line.strip()
            if line.startswith("TITLE_EN:"):
                result["title_en"] = line[9:].strip()
            elif line.startswith("TITLE_DE:"):
                result["title_de"] = line[9:].strip()
            elif line.startswith("DESC_EN:"):
                result["desc_en"] = line[8:].strip()
            elif line.startswith("DESC_DE:"):
                result["desc_de"] = line[8:].strip()
            elif line.startswith("CAPTION_EN:"):
                result["caption_en"] = self._parse_hashtags(line[11:])
            elif line.startswith("CAPTION_DE:"):
                result["caption_de"] = self._parse_hashtags(line[11:])
            elif line.startswith("COMMENT_EN:"):
                result["comment_en"] = self._parse_hashtags(line[11:])
            elif line.startswith("COMMENT_DE:"):
                result["comment_de"] = self._parse_hashtags(line[11:])
            elif line.startswith("LOCATION_EN:"):
                loc = line[12:].strip()
                if loc.lower() != "unknown":
                    result["location_en"] = loc
            elif line.startswith("LOCATION_DE:"):
                loc = line[12:].strip()
                if loc.lower() not in ("unknown", "unbekannt"):
                    result["location_de"] = loc

        return result

    def _parse_hashtags(self, text: str) -> list[str]:
        """Parse hashtags from a string."""
        # Handle both space-separated and comma-separated
        text = text.replace(",", " ")
        tags = []
        for raw_word in text.split():
            word = raw_word.strip()
            if not word:
                continue
            if not word.startswith("#"):
                word = f"#{word}"
            tag = word.lower().replace(" ", "")
            if len(tag) > 1:  # Skip empty # tags
                tags.append(tag)
        return tags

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

    @staticmethod
    def is_available() -> bool:
        """Check if image analysis is available (API key set)."""
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
