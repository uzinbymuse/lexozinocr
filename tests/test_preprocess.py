from __future__ import annotations

import asyncio
import io

from PIL import Image

from lexo.domain.models import OcrResult, PageImage
from lexo.pipeline.engine import OcrEngine
from lexo.pipeline.preprocess import (
    PreprocessOptions,
    options_active,
    preprocess_image_bytes,
    preprocess_page_image,
)


def _png(width: int = 20, height: int = 10, color: tuple[int, int, int] = (120, 80, 200)) -> bytes:
    image = Image.new("RGB", (width, height), color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _open(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_defaults_are_inactive() -> None:
    options = PreprocessOptions()
    assert not options_active(options)
    original = _png()
    assert preprocess_image_bytes(original, options) is original


def test_upscale_doubles_dimensions() -> None:
    result = preprocess_image_bytes(_png(20, 10), PreprocessOptions(upscale=2.0))
    with _open(result) as image:
        assert image.size == (40, 20)


def test_grayscale_and_contrast() -> None:
    options = PreprocessOptions(grayscale=True, contrast=1.2)
    result = preprocess_image_bytes(_png(), options)
    with _open(result) as image:
        assert image.mode == "L"


def test_page_image_wrapper_preserves_metadata() -> None:
    page = PageImage(doc_id="d", index=3, image_bytes=_png(), dpi=200, mimetype="image/png")
    out = preprocess_page_image(page, PreprocessOptions(upscale=2.0))
    assert out.doc_id == page.doc_id
    assert out.index == 3
    assert out.dpi == 200
    with _open(out.image_bytes) as image:
        assert image.size == (40, 20)


def test_bad_image_bytes_fall_back_to_original() -> None:
    broken = b"not an image"
    assert preprocess_image_bytes(broken, PreprocessOptions(upscale=2.0)) == broken


class CaptureProvider:
    name = "capture"
    supports_offline = True

    def __init__(self) -> None:
        self.sizes: list[tuple[int, int]] = []

    async def ocr_page(self, image: PageImage, *, lang: str | None = None) -> OcrResult:
        with _open(image.image_bytes) as opened:
            self.sizes.append(opened.size)
        return OcrResult(text="ok")

    async def health_check(self) -> bool:
        return True


def test_engine_preprocess_hook_sees_upscaled_page() -> None:
    provider = CaptureProvider()
    page = PageImage(doc_id="d", index=0, image_bytes=_png(20, 10), dpi=72)
    options = PreprocessOptions(upscale=2.0, grayscale=True)
    engine = OcrEngine(
        provider,
        concurrency=1,
        retry_base_delay=0,
        preprocess=lambda image: preprocess_page_image(image, options),
    )
    asyncio.run(engine.run([page]))
    assert provider.sizes == [(40, 20)]
