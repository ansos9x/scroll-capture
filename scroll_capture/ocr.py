"""Trích văn bản từ ảnh bằng OCR có sẵn của Windows 10/11."""
from __future__ import annotations

import asyncio
import sys

import cv2
import numpy as np

from .export import split_rows


class OcrUnavailable(RuntimeError):
    pass


def _tiles(img_bgr: np.ndarray, max_dim: int) -> list[np.ndarray]:
    h, w = img_bgr.shape[:2]
    scale = 2 if w * 2 <= max_dim else 1
    if w > max_dim:
        scale = max_dim / w
    tile_h = max(64, int(min(max_dim, 4000) / scale))
    tiles = []
    for y0, y1 in split_rows(img_bgr, tile_h):
        part = img_bgr[y0:y1]
        if scale != 1:
            interp = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
            part = cv2.resize(part, None, fx=scale, fy=scale, interpolation=interp)
        tiles.append(part)
    return tiles


_DIGIT_FIX = str.maketrans({"Ø": "0", "O": "0", "I": "1", "l": "1"})


def _fix_token(text: str) -> str:
    """Số 0 có gạch chéo của font console hay bị đọc thành Ø."""
    if text.count("Ø") >= 2 and all(c.isdigit() or c in "ØOIl" for c in text):
        return text.translate(_DIGIT_FIX)
    return text


def group_words(words: list[tuple[float, float, float, float, str]]) -> list[str]:
    """Gom các từ (x, y, w, h, text) cùng hàng ngang thành một dòng, trái sang phải."""
    rows: list[list] = []  # [tâm y, chiều cao, [(x, text)]]
    for x, y, w, h, text in sorted(words, key=lambda t: t[1] + t[3] / 2):
        cy = y + h / 2
        if rows and abs(cy - rows[-1][0]) < 0.5 * max(h, rows[-1][1]):
            row = rows[-1]
            n = len(row[2])
            row[0] = (row[0] * n + cy) / (n + 1)
            row[1] = max(row[1], h)
            row[2].append((x, text))
        else:
            rows.append([cy, h, [(x, text)]])
    return [" ".join(_fix_token(t) for _, t in sorted(r[2])) for r in rows]


async def _run(img_bgr: np.ndarray, progress) -> str:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise OcrUnavailable(
            "Windows chưa cài gói ngôn ngữ OCR. Vào Settings > Time & language > "
            "Language để thêm tiếng Anh hoặc tiếng Việt."
        )
    max_dim = int(OcrEngine.max_image_dimension)
    tiles = _tiles(img_bgr, max_dim)
    lines: list[str] = []
    for i, tile in enumerate(tiles):
        bgra = cv2.cvtColor(tile, cv2.COLOR_BGR2BGRA)
        writer = DataWriter()
        writer.write_bytes(bgra.tobytes())
        bitmap = SoftwareBitmap.create_copy_with_alpha_from_buffer(
            writer.detach_buffer(),
            BitmapPixelFormat.BGRA8,
            bgra.shape[1],
            bgra.shape[0],
            BitmapAlphaMode.IGNORE,
        )
        result = await engine.recognize_async(bitmap)
        words = []
        for line in result.lines:
            for word in line.words:
                r = word.bounding_rect
                words.append((r.x, r.y, r.width, r.height, word.text))
        lines.extend(group_words(words))
        if progress:
            progress(i + 1, len(tiles))
    return "\n".join(lines)


def ocr_image(img_bgr: np.ndarray, progress=None) -> str:
    if sys.platform != "win32":
        raise OcrUnavailable("OCR chỉ hỗ trợ trên Windows 10/11.")
    try:
        import winrt.windows.media.ocr  # noqa: F401
    except ImportError as exc:
        raise OcrUnavailable(f"Thiếu thư viện OCR của Windows: {exc}") from exc
    return asyncio.run(_run(img_bgr, progress))
