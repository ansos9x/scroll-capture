"""Xuất ảnh ghép ra PNG / PDF nhiều trang."""
from __future__ import annotations

import numpy as np
from PIL import Image

A4_RATIO = 297 / 210


def _to_pil(img_bgr: np.ndarray) -> Image.Image:
    return Image.fromarray(np.ascontiguousarray(img_bgr[:, :, ::-1]))


def split_rows(img_bgr: np.ndarray, page_h: int, search_ratio: float = 0.15) -> list[tuple[int, int]]:
    """Chia ảnh thành các đoạn cao tối đa page_h, ưu tiên cắt ở hàng trống."""
    h = img_bgr.shape[0]
    page_h = max(1, int(page_h))
    flat = img_bgr.reshape(h, -1)
    uniform = flat.max(axis=1) == flat.min(axis=1)
    cuts, y = [], 0
    while h - y > page_h:
        end = y + page_h
        lo = max(y + 1, end - int(page_h * search_ratio))
        idx = np.nonzero(uniform[lo:end])[0]
        if len(idx):
            end = lo + int(idx[-1]) + 1
        cuts.append((y, end))
        y = end
    cuts.append((y, h))
    return cuts


def save_png(img_bgr: np.ndarray, path: str) -> None:
    _to_pil(img_bgr).save(path, format="PNG", optimize=False)


def save_pdf(img_bgr: np.ndarray, path: str, dpi: float = 96.0) -> int:
    """Lưu PDF nhiều trang tỉ lệ A4; trả về số trang."""
    w = img_bgr.shape[1]
    page_h = int(round(w * A4_RATIO))
    pages = []
    for y0, y1 in split_rows(img_bgr, page_h):
        page = Image.new("RGB", (w, page_h), "white")
        page.paste(_to_pil(img_bgr[y0:y1]), (0, 0))
        pages.append(page)
    pages[0].save(path, format="PDF", save_all=True, append_images=pages[1:], resolution=dpi)
    return len(pages)
