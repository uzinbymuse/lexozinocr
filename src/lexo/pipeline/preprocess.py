"""Image preprocessing before OCR: optional 2x upscale, grayscale, contrast boost.

All helpers are pure functions over image bytes, so they are unit-testable
without Google or a UI. Preprocessed bytes are what get uploaded to the OCR
provider instead of the raw rendered page image.

Best effort only: if Pillow fails on a particular image, the original bytes are
returned unchanged and OCR proceeds with the un-preprocessed page.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from lexo.domain.models import PageImage

JPEG_QUALITY = 85


@dataclass(frozen=True)
class PreprocessOptions:
    """Per-run OCR preprocessing toggles. All defaults are no-ops."""

    upscale: float = 1.0  # multiplier; 1.0 = off, 2.0 = 2x LANCZOS upscale
    grayscale: bool = False
    contrast: float = 1.0  # factor; 1.0 = off, 1.2 = 20% boost


def options_active(options: PreprocessOptions) -> bool:
    return options.upscale > 1.0 or options.grayscale or options.contrast != 1.0


def preprocess_image_bytes(image_bytes: bytes, options: PreprocessOptions) -> bytes:
    """Apply the requested preprocessing to raw image bytes; no-op if inactive."""
    if not options_active(options):
        return image_bytes
    try:
        from PIL import Image, ImageEnhance

        with Image.open(io.BytesIO(image_bytes)) as source:
            img: Image.Image = source
            if options.upscale > 1.0:
                new_size = (int(img.width * options.upscale), int(img.height * options.upscale))
                img = img.resize(new_size, Image.Resampling.LANCZOS)
            if options.grayscale:
                img = img.convert("L")
            if options.contrast != 1.0:
                img = ImageEnhance.Contrast(img).enhance(options.contrast)
            out = io.BytesIO()
            fmt = "JPEG" if image_bytes[:3] == b"\xff\xd8\xff" else "PNG"
            if fmt == "JPEG" and img.mode not in ("L", "RGB"):
                img = img.convert("RGB")
            img.save(out, format=fmt, **({"quality": JPEG_QUALITY} if fmt == "JPEG" else {}))
            return out.getvalue()
    except Exception:
        # Best effort: never fail an OCR run because preprocessing broke.
        return image_bytes


def preprocess_page_image(image: PageImage, options: PreprocessOptions) -> PageImage:
    """Return a copy of the page image with preprocessing applied, or the
    original when no option is active."""
    if not options_active(options):
        return image
    return PageImage(
        doc_id=image.doc_id,
        index=image.index,
        image_bytes=preprocess_image_bytes(image.image_bytes, options),
        dpi=image.dpi,
        mimetype=image.mimetype,
    )
