"""A file someone gives, as the AI reads it: its text, or the pictures of its pages when it has
none (a photo, a scan)."""

import base64
import io
import logging
from typing import Any, BinaryIO

import pdfplumber
from PIL import Image, ImageOps

from app.core.errors import ApiError
from app.documents.pages import extract_pages
from app.domain.filetypes import JPEG, PDF, PNG

logger = logging.getLogger("pilao.paper")

IMAGES = frozenset({PNG.mime, JPEG.mime})
MAX_PHOTOS = 6
IMAGE_SIDE = 2000  # pixels: a page read well, a request that stays light
MIN_TEXT_CHARS = 60  # below this a PDF is a scan: its pages are sent as images


def open_image(fileobj: BinaryIO) -> Image.Image:
    """The photo upright (the phone writes how it was held), at the size it is read."""
    fileobj.seek(0)
    try:
        image = ImageOps.exif_transpose(Image.open(fileobj)).convert("RGB")
    except Exception as exc:
        raise ApiError(422, "unreadable_image", "Photo illisible : reprenez-la.") from exc
    image.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
    return image


def image_part(image: Image.Image) -> dict[str, Any]:
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=85)
    content = base64.b64encode(out.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{JPEG.mime};base64,{content}"}}


def content_of(fileobj: BinaryIO, mime: str) -> tuple[str | None, list[dict[str, Any]]]:
    """The text of the file, or the images of its pages when it has none."""
    if mime in IMAGES:
        return None, [image_part(open_image(fileobj))]
    pages = extract_pages(fileobj, mime, None).pages
    text = "\n\n".join(f"[p.{p.page}]\n{p.text}" for p in pages if p.text and p.text.strip())
    if mime != PDF.mime or len(text) >= MIN_TEXT_CHARS:
        return text or None, []
    fileobj.seek(0)
    try:
        with pdfplumber.open(fileobj) as pdf:  # type: ignore[arg-type]
            images = [p.to_image(resolution=150).original for p in pdf.pages[:MAX_PHOTOS]]
    except Exception:  # noqa: BLE001 - corrupt or locked: a photo, or typed by hand
        logger.info("a PDF that does not open")
        return None, []
    for image in images:
        image.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
    return None, [image_part(image) for image in images]
