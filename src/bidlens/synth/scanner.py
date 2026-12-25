"""Turns a clean PDF into something that looks scanned: a tilted, noisy picture."""

import io
from dataclasses import dataclass
from random import Random

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter

from bidlens.scans import PDFIUM


@dataclass(frozen=True)
class Look:
    """How bad the scanner is."""

    dpi: int = 150
    tilt: float = 1.0  # degrees, at most, either way
    blur: float = 0.6
    noise: float = 10.0
    paper: int = 245  # 255 is pure white
    ink: int = 30  # 0 is pure black
    quality: int = 60  # JPEG quality


def scan_pdf(data: bytes, rng: Random, look: Look | None = None) -> bytes:
    look = look or Look()
    with PDFIUM:
        document = pdfium.PdfDocument(data)
        pages = [page.render(scale=look.dpi / 72).to_pil() for page in document]
        document.close()
    pictures = [_scan(page, rng, look) for page in pages]
    out = io.BytesIO()
    pictures[0].save(
        out,
        "PDF",
        save_all=True,
        append_images=pictures[1:],
        resolution=look.dpi,
        quality=look.quality,
        creationDate=None,
        modDate=None,
    )
    return out.getvalue()


def _scan(page: Image.Image, rng: Random, look: Look) -> Image.Image:
    grey = page.convert("L").rotate(
        rng.uniform(-look.tilt, look.tilt), Image.Resampling.BICUBIC, fillcolor=255
    )
    grey = grey.filter(ImageFilter.GaussianBlur(look.blur))
    dots = np.asarray(grey, dtype=float) / 255 * (look.paper - look.ink) + look.ink
    dots += np.random.default_rng(rng.randrange(2**32)).normal(
        0, look.noise, dots.shape
    )
    return Image.fromarray(dots.clip(0, 255).astype("uint8"))
