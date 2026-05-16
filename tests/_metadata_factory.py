"""Helpers that build in-memory JPEGs with embedded metadata for tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import piexif
from PIL import Image


def make_jpeg(
    path: Path,
    *,
    size: tuple[int, int] = (32, 32),
    color: str = "blue",
    zeroth: dict[int, Any] | None = None,
    exif_ifd: dict[int, Any] | None = None,
    gps: dict[int, Any] | None = None,
    xmp: bytes | None = None,
) -> Path:
    """Build a tiny JPEG with optional EXIF, GPS, and XMP packet.

    `zeroth` and `exif_ifd` accept piexif tag IDs (see `piexif.ImageIFD`
    and `piexif.ExifIFD`). `gps` uses `piexif.GPSIFD` tag IDs. Returns
    the same `path` it wrote to, for chaining in tests.
    """
    img = Image.new("RGB", size, color)

    exif_dict: dict[str, dict[int, Any]] = {
        "0th": zeroth or {},
        "Exif": exif_ifd or {},
        "GPS": gps or {},
        "Interop": {},
        "1st": {},
        "thumbnail": None,
    }
    exif_bytes = piexif.dump(exif_dict)

    save_kwargs: dict[str, Any] = {"format": "JPEG", "exif": exif_bytes}
    if xmp is not None:
        save_kwargs["xmp"] = xmp

    img.save(path, **save_kwargs)
    return path


def xmp_packet(
    *,
    title: str | None = None,
    description: str | None = None,
    subjects: list[str] | None = None,
) -> bytes:
    """Build a minimal but valid XMP packet with Dublin Core fields."""
    title_block = (
        f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{title}</rdf:li></rdf:Alt></dc:title>'
        if title
        else ""
    )
    desc_block = (
        f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{description}'
        "</rdf:li></rdf:Alt></dc:description>"
        if description
        else ""
    )
    subj_block = ""
    if subjects:
        items = "".join(f"<rdf:li>{s}</rdf:li>" for s in subjects)
        subj_block = f"<dc:subject><rdf:Bag>{items}</rdf:Bag></dc:subject>"

    body = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"{title_block}{desc_block}{subj_block}"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
    )
    return body.encode("utf-8")
