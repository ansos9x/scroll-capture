"""Ghép các khung hình chụp cùng một vùng cuộn dọc thành một ảnh dài."""
from __future__ import annotations

import cv2
import numpy as np

FEATURE_BINS = 48
FEATURE_TOL = 2.0
PIXEL_TOL = 24
MAX_BAND_RATIO = 0.4
MIN_INFO_ROWS = 4
FEATURE_MATCH_RATIO = 0.85
MAX_MISMATCH = 0.02
MAX_CANDIDATES = 200


def _gray(frame: np.ndarray) -> np.ndarray:
    if frame.ndim == 2:
        return frame
    return cv2.cvtColor(frame[:, :, :3], cv2.COLOR_BGR2GRAY)


def _content_width(width: int) -> int:
    # Bỏ mép phải (thanh cuộn) khi so khớp.
    return max(1, width - max(20, width // 50)) if width > 80 else width


def _features(gray: np.ndarray) -> np.ndarray:
    return cv2.resize(
        gray.astype(np.float32), (FEATURE_BINS, gray.shape[0]), interpolation=cv2.INTER_AREA
    )


def _info_rows(gray: np.ndarray) -> np.ndarray:
    return (gray.max(axis=1).astype(np.int16) - gray.min(axis=1)) > 12


def _rows_equal(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    diff = np.abs(a.astype(np.int16) - b) > PIXEL_TOL
    return diff.mean(axis=1) < 0.002


def estimate_shift(prev: np.ndarray, new: np.ndarray) -> int | None:
    """Số hàng nội dung đã dịch lên (dương = cuộn xuống). None nếu không khớp."""
    h = prev.shape[0]
    fa, fb = _features(prev), _features(new)
    info = _info_rows(prev)
    edges = None
    if info.sum() < MIN_INFO_ROWS:
        # Nội dung chỉ gồm các dải ngang đồng màu: dùng các hàng đổi màu theo chiều dọc.
        rows = prev.astype(np.int16)
        edges = np.zeros(h, bool)
        edges[1:] = np.abs(rows[1:] - rows[:-1]).max(axis=1) > 12
        if edges.sum() < MIN_INFO_ROWS:
            return 0
        info = np.ones(h, bool)
    need = FEATURE_BINS - 2
    candidates = []
    for d in range(-(h - 1), h):
        if d >= 0:
            sa, sb = slice(d, h), slice(0, h - d)
        else:
            sa, sb = slice(0, h + d), slice(-d, h)
        inf = info[sa]
        total = int(inf.sum())
        if total < MIN_INFO_ROWS:
            continue
        if edges is not None and edges[sa].sum() < MIN_INFO_ROWS:
            continue  # phần chồng lấp phẳng màu thì không đủ để xác định
        match = (np.abs(fa[sa] - fb[sb]) < FEATURE_TOL).sum(axis=1) >= need
        matched = int((match & inf).sum())
        if matched >= FEATURE_MATCH_RATIO * total:
            candidates.append((matched, d, sa, sb))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (-c[0], abs(c[1])))
    best = None
    for matched, d, sa, sb in candidates[:MAX_CANDIDATES]:
        inf = info[sa]
        diff = np.abs(prev[sa][inf].astype(np.int16) - new[sb][inf]) > PIXEL_TOL
        mismatch = float(diff.mean())
        key = (round(mismatch, 4), -matched, abs(d))
        if best is None or key < best[0]:
            best = (key, d, mismatch)
    if best is None or best[2] > MAX_MISMATCH:
        return None
    return best[1]


class Stitcher:
    def __init__(self, max_height: int = 120_000):
        self.max_height = max_height
        self.reset()

    def reset(self) -> None:
        self._buf: np.ndarray | None = None
        self._h = 0
        self._prev: np.ndarray | None = None
        self._prev_gray: np.ndarray | None = None
        self._first: np.ndarray | None = None
        self._last: np.ndarray | None = None
        self._top = 0
        self._bot = 0
        self._bands_fixed = False
        self._pos = 0
        self.gaps: list[int] = []
        self.frames = 0

    @property
    def height(self) -> int:
        if self._first is None:
            return 0
        return self._top + self._h + self._bot

    @property
    def body_height(self) -> int:
        if self._first is None:
            return 0
        return self._first.shape[0] - self._top - self._bot

    @property
    def full(self) -> bool:
        return self.height >= self.max_height

    def _ensure(self, rows: int) -> None:
        assert self._buf is not None
        if rows > self._buf.shape[0]:
            cap = max(rows, self._buf.shape[0] * 2)
            buf = np.empty((cap,) + self._buf.shape[1:], dtype=np.uint8)
            buf[: self._h] = self._buf[: self._h]
            self._buf = buf

    def _write(self, body: np.ndarray, pos: int) -> int:
        """Ghi body vào canvas tại pos; trả về số hàng mới thêm."""
        assert self._buf is not None
        n = body.shape[0]
        added = 0
        if pos < 0:
            shift = -pos
            self._ensure(self._h + shift)
            self._buf[shift : self._h + shift] = self._buf[: self._h].copy()
            self._h += shift
            self.gaps = [g + shift for g in self.gaps]
            pos = 0
            added += shift
        end = pos + n
        if end > self._h:
            self._ensure(end)
            added += end - self._h
            self._h = end
        self._buf[pos:end] = body
        self._pos = pos
        return added

    def _bands(self, a: np.ndarray, b: np.ndarray) -> tuple[int, int]:
        eq = _rows_equal(a, b)
        h = len(eq)
        if eq.all():
            return h, 0
        top = int(np.argmin(eq))
        bot = int(np.argmin(eq[::-1]))
        cap = int(h * MAX_BAND_RATIO)
        return min(top, cap), min(bot, cap)

    def add(self, frame: np.ndarray) -> dict:
        frame = np.ascontiguousarray(frame[:, :, :3])
        gray = _gray(frame)[:, : _content_width(frame.shape[1])]
        if self._first is None:
            self._first = self._last = frame
            self._buf = frame.copy()
            self._h = frame.shape[0]
            self._prev, self._prev_gray = frame, gray
            self.frames = 1
            return {"status": "first", "added": frame.shape[0]}
        if frame.shape != self._first.shape:
            raise ValueError("Kích thước khung hình thay đổi")
        h = frame.shape[0]
        assert self._prev_gray is not None
        if self._bands_fixed:
            top, bot = self._top, self._bot
            if _rows_equal(self._prev_gray, gray).all():
                return {"status": "same", "added": 0}
        else:
            top, bot = self._bands(self._prev_gray, gray)
            if top >= h:
                return {"status": "same", "added": 0}
        d = estimate_shift(self._prev_gray[top : h - bot], gray[top : h - bot])
        self.frames += 1
        if not self._bands_fixed:
            if d == 0:
                self._buf[:h] = frame
                self._prev, self._prev_gray, self._last = frame, gray, frame
                return {"status": "updated", "added": 0}
            # Lần cuộn đầu tiên: cố định phần đầu/chân trang đứng yên.
            self._top, self._bot, self._bands_fixed = top, bot, True
            assert self._prev is not None
            body0 = self._prev[top : h - bot]
            self._buf = body0.copy()
            self._h = body0.shape[0]
            self._pos = 0
        body = frame[top : h - bot]
        self._prev, self._prev_gray, self._last = frame, gray, frame
        if d is None:
            self.gaps.append(self._h)
            added = self._write(body, self._h)
            return {"status": "gap", "added": added}
        added = self._write(body, self._pos + d)
        return {"status": "appended" if added else "updated", "added": added}

    def image(self) -> np.ndarray | None:
        if self._first is None or self._buf is None:
            return None
        if not self._bands_fixed:
            return self._buf[: self._h].copy()
        assert self._last is not None
        h = self._first.shape[0]
        parts = [self._first[: self._top], self._buf[: self._h]]
        if self._bot:
            parts.append(self._last[h - self._bot :])
        return np.vstack(parts)

    def tail(self, rows: int) -> np.ndarray | None:
        if self._buf is None:
            return None
        return self._buf[max(0, self._h - rows) : self._h]
