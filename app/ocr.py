"""OCR تصویر اطلاعیه — tesseract با زبان فارسی (در صورت نصب)."""
from __future__ import annotations

import io
import logging

log = logging.getLogger(__name__)


def extract_text_from_image(data: bytes) -> str:
    """متن فارسی/انگلیسی تصویر را برمی‌گرداند؛ اگر tesseract در دسترس نبود ''."""
    try:
        import pytesseract
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        txt = pytesseract.image_to_string(img, lang="fas+eng")
        return (txt or "").strip()
    except Exception as e:  # noqa: BLE001
        log.info("OCR unavailable/failed: %s", e)
        return ""
