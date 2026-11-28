"""Trích văn bản từ ảnh bằng OCR có sẵn của Windows 10/11."""
from __future__ import annotations

import asyncio
import re
import sys

import cv2
import numpy as np

from .export import split_rows


class OcrUnavailable(RuntimeError):
    pass


DEFAULT_SCALE = 2.0


def _prepare(img_bgr: np.ndarray, invert: bool | None) -> np.ndarray:
    """Nền tối chữ sáng (console) được đảo màu: OCR của Windows đọc chữ tối trên nền sáng tốt hơn."""
    if invert is None:
        invert = float(cv2.cvtColor(img_bgr[::4, ::4], cv2.COLOR_BGR2GRAY).mean()) < 110
    return 255 - img_bgr if invert else img_bgr


def _tiles(img_bgr: np.ndarray, max_dim: int, want: float = DEFAULT_SCALE) -> list[tuple[np.ndarray, int, float]]:
    """Cắt ảnh dài thành các phần vừa giới hạn OCR: (ảnh đã phóng, y gốc, tỉ lệ)."""
    h, w = img_bgr.shape[:2]
    scale = min(want, max_dim / w)
    tile_h = max(64, int(min(max_dim, 4000) / scale))
    tiles = []
    for y0, y1 in split_rows(img_bgr, tile_h):
        part = img_bgr[y0:y1]
        if scale != 1:
            interp = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
            part = cv2.resize(part, None, fx=scale, fy=scale, interpolation=interp)
        tiles.append((part, y0, scale))
    return tiles


_ZERO_AFTER = re.compile(r"(?<=[0-9Ø])Ø|Ø(?=Ø)")
_NUMERIC_LOOKALIKE = str.maketrans({"Ø": "0", "O": "0", "I": "1", "l": "1"})


def _fix_token(text: str) -> str:
    """Số 0 có gạch chéo của font console hay bị đọc thành Ø."""
    if text.startswith("Ø") and text.count("Ø") == 1:
        return text  # có thể là ký hiệu đường kính thật (Ø12)
    if any(c.isdigit() or c == "Ø" for c in text) and all(c.isdigit() or c in "ØOIl" for c in text):
        return text.translate(_NUMERIC_LOOKALIKE)
    return _ZERO_AFTER.sub("0", text)


def _no_space(a: str, b: str) -> bool:
    """Chữ Hán và kana viết liền; Hangul và chữ Latin toàn chiều rộng vẫn cách từ bằng khoảng trắng."""
    return any("\u2e80" <= c <= "\u9fff" and not "\u3130" <= c <= "\u318f" for c in (a, b))


def group_words(words: list[tuple[float, float, float, float, str]]) -> list[str]:
    """Gom các từ (x, y, w, h, text) cùng hàng ngang thành một dòng, giữ khoảng trắng theo vị trí."""
    words = [w for w in words if w[4]]
    if not words:
        return []
    rows: list[list] = []  # [tâm y, chiều cao, [(x, w, text)]]
    for x, y, w, h, text in sorted(words, key=lambda t: t[1] + t[3] / 2):
        cy = y + h / 2
        if rows and abs(cy - rows[-1][0]) < 0.5 * min(h, rows[-1][1]):
            row = rows[-1]
            n = len(row[2])
            row[0] = (row[0] * n + cy) / (n + 1)
            row[1] = min(row[1], h)
            row[2].append((x, w, text))
        else:
            rows.append([cy, h, [(x, w, text)]])
    char_w = float(np.median([w / len(t) for _, _, w, _, t in words])) or 1.0
    left = min(w[0] for w in words)
    out = []
    for _, _, items in rows:
        items.sort()
        line = " " * max(0, round((items[0][0] - left) / char_w))
        row_w = float(np.median([w / len(t) for _, w, t in items])) or char_w
        end = None
        for x, w, text in items:
            if end is not None:
                gap = (x - end) / row_w  # theo cỡ chữ của chính dòng này
                # Chỉ nối liền khi ranh giới là ký hiệu (vd. "payload" + "=12"); hai từ chữ luôn cách nhau.
                # Chữ CJK không dùng khoảng trắng giữa các từ nên cũng được nối liền.
                symbol = not (line[-1].isalnum() and text[0].isalnum()) or _no_space(line[-1], text[0])
                line += " " * (0 if gap < 0.3 and symbol else max(1, round(gap)))
            line += _fix_token(text)
            end = x + w
        out.append(line)
    return out


async def _run(img_bgr: np.ndarray, progress, scale=DEFAULT_SCALE, invert=None, lang=None) -> str:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = None if lang else OcrEngine.try_create_from_user_profile_languages()
    if lang:
        engine = OcrEngine.try_create_from_language(Language(lang))
    if engine is None:
        engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise OcrUnavailable(
            "Windows chưa cài gói ngôn ngữ OCR. Vào Settings > Time & language > "
            "Language để thêm tiếng Anh hoặc tiếng Việt."
        )
    max_dim = int(OcrEngine.max_image_dimension)
    tiles = _tiles(_prepare(img_bgr, invert), max_dim, scale)
    words = []
    for i, (tile, y0, k) in enumerate(tiles):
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
        for line in result.lines:
            for word in line.words:
                r = word.bounding_rect
                words.append((r.x / k, y0 + r.y / k, r.width / k, r.height / k, word.text))
        if progress:
            progress(i + 1, len(tiles))
    return "\n".join(group_words(words))


def ocr_image(img_bgr: np.ndarray, progress=None, **options) -> str:
    if sys.platform != "win32":
        raise OcrUnavailable("OCR chỉ hỗ trợ trên Windows 10/11.")
    try:
        import winrt.windows.media.ocr  # noqa: F401
    except ImportError as exc:
        raise OcrUnavailable(f"Thiếu thư viện OCR của Windows: {exc}") from exc
    return asyncio.run(_run(img_bgr, progress, **options))
