"""Lớp phủ chọn vùng: tự nhận diện cửa sổ/khung dưới con trỏ hoặc kéo để khoanh tay."""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from . import platform_util as pu

MIN_AUTO_W, MIN_AUTO_H = 150, 80
DRAG_THRESHOLD = 6
REPROBE_SECONDS = 0.4
MOVE_PROBE_SECONDS = 0.1
HINT = (
    "Di chuột: tự nhận diện cửa sổ/khung  •  Nhấp: chọn  •  Kéo: khoanh tay  •  "
    "Lăn chuột: mở rộng/thu hẹp  •  Esc: hủy"
)


def screen_phys_rect(screen) -> tuple[int, int, int, int]:
    g, dpr = screen.geometry(), screen.devicePixelRatio()
    return g.x(), g.y(), round(g.width() * dpr), round(g.height() * dpr)


def np_to_qimage(img_bgr: np.ndarray) -> QImage:
    img = np.ascontiguousarray(img_bgr[:, :, :3])
    h, w = img.shape[:2]
    return QImage(img.data, w, h, 3 * w, QImage.Format.Format_BGR888).copy()


class _ScreenOverlay(QWidget):
    def __init__(self, selector: "RegionSelector", screen, shot: np.ndarray):
        super().__init__(None)
        self.sel = selector
        self.scr = screen
        self.px, self.py, self.pw, self.ph = screen_phys_rect(screen)
        self.dpr = screen.devicePixelRatio()
        self.bg = QPixmap.fromImage(np_to_qimage(shot))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowOpacity(0.995)  # buộc cửa sổ dạng layered để có thể xuyên chuột khi dò
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGeometry(screen.geometry())
        self.press: QPoint | None = None
        self.drag_rect: tuple[int, int, int, int] | None = None

    # -- chuyển đổi toạ độ ---------------------------------------------
    def to_phys(self, local) -> tuple[int, int]:
        return (
            self.px + int(round(local.x() * self.dpr)),
            self.py + int(round(local.y() * self.dpr)),
        )

    def to_local(self, rect) -> QRectF:
        l, t, r, b = rect
        return QRectF(
            (l - self.px) / self.dpr, (t - self.py) / self.dpr, (r - l) / self.dpr, (b - t) / self.dpr
        )

    def clip(self, rect):
        l, t, r, b = rect
        return (
            max(l, self.px), max(t, self.py), min(r, self.px + self.pw), min(b, self.py + self.ph)
        )

    # -- sự kiện ----------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.bg)
        p.fillRect(self.rect(), QColor(0, 0, 0, 110))
        rect = self.drag_rect or (self.sel.current if self.sel.active is self else None)
        if rect:
            r = self.to_local(self.clip(rect))
            src = QRectF(r.x() * self.dpr, r.y() * self.dpr, r.width() * self.dpr, r.height() * self.dpr)
            p.drawPixmap(r, self.bg, src)
            p.setPen(QPen(QColor(255, 60, 60), 2))
            p.drawRect(r)
            w, h = rect[2] - rect[0], rect[3] - rect[1]
            label = f"{w} × {h}"
            p.setFont(QFont("Segoe UI", 10))
            tw = p.fontMetrics().horizontalAdvance(label) + 12
            ly = r.y() - 24 if r.y() > 26 else r.y() + 4
            box = QRectF(r.x(), ly, tw, 20)
            p.fillRect(box, QColor(255, 60, 60))
            p.setPen(QColor("white"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
        p.setFont(QFont("Segoe UI", 10))
        tw = p.fontMetrics().horizontalAdvance(HINT) + 24
        box = QRectF((self.width() - tw) / 2, 12, tw, 28)
        p.fillRect(box, QColor(0, 0, 0, 190))
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, HINT)

    def mouseMoveEvent(self, e):
        if self.press is not None:
            pos = e.position().toPoint()
            if self.drag_rect or (pos - self.press).manhattanLength() > DRAG_THRESHOLD:
                x0, y0 = self.to_phys(self.press)
                x1, y1 = self.to_phys(pos)
                self.drag_rect = self.clip((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
                self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.press = e.position().toPoint()
        elif e.button() == Qt.MouseButton.RightButton:
            self.sel.finish(None)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.press is None:
            return
        self.press = None
        rect = self.drag_rect or (self.sel.current if self.sel.active is self else None)
        self.drag_rect = None
        if rect:
            rect = self.clip(rect)
            if rect[2] - rect[0] >= 20 and rect[3] - rect[1] >= 20:
                self.sel.finish(rect)
                return
        self.update()

    def wheelEvent(self, e):
        self.sel.step_level(1 if e.angleDelta().y() > 0 else -1)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.sel.finish(None)


class RegionSelector(QWidget):
    """Điều phối lớp phủ trên mọi màn hình. selected(rect|None) với rect = (l, t, r, b) vật lý."""

    selected = Signal(object)

    def __init__(self):
        super().__init__()
        self.overlays: list[_ScreenOverlay] = []
        self.active: _ScreenOverlay | None = None
        self.current: tuple[int, int, int, int] | None = None
        self.chain: list[tuple[int, int, int, int]] = []
        self.level = 0
        self.top_windows: list[tuple[int, int, int, int]] = []
        self._last_pt: tuple[int, int] | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._probe)

    def start(self) -> None:
        self.top_windows = pu.list_top_windows()
        self.current, self.chain, self._last_pt, self._last_probe = None, [], None, 0.0
        sct = pu.new_screen_grabber()
        try:
            for screen in QGuiApplication.screens():
                x, y, w, h = screen_phys_rect(screen)
                shot = np.asarray(sct.grab({"left": x, "top": y, "width": w, "height": h}))
                self.overlays.append(_ScreenOverlay(self, screen, shot))
        finally:
            sct.close()
        for ov in self.overlays:
            ov.show()
            ov.raise_()
        if self.overlays:
            self.overlays[0].activateWindow()
        self.timer.start()

    def finish(self, rect) -> None:
        self.timer.stop()
        for ov in self.overlays:
            ov.close()
            ov.deleteLater()
        self.overlays, self.active = [], None
        self.selected.emit(rect)

    def _overlay_at_cursor(self):
        pos = QCursor.pos()
        for ov in self.overlays:
            if ov.geometry().contains(pos):
                return ov, ov.to_phys(pos - ov.geometry().topLeft())
        return None, None

    def _probe(self) -> None:
        # Esc vẫn hủy được khi một cửa sổ khác vừa chiếm tiêu điểm bàn phím.
        if pu.key_down(0x1B):
            self.finish(None)
            return
        ov, pt = self._overlay_at_cursor()
        if ov is None or any(o.press is not None for o in self.overlays):
            return
        # Dò lại cả khi chuột đứng yên: trình duyệt dựng cây phần tử chậm hơn lần hỏi đầu.
        now = time.monotonic()
        if now - self._last_probe < (REPROBE_SECONDS if pt == self._last_pt else MOVE_PROBE_SECONDS):
            return
        self._last_pt, self._last_probe = pt, now
        for o in self.overlays:
            pu.set_click_through(int(o.winId()), True)
        try:
            chain, scrollable = pu.probe_at(*pt)
        finally:
            for o in self.overlays:
                pu.set_click_through(int(o.winId()), False)
        if not chain:
            chain = [r for r in self.top_windows if self._inside(r, pt)][:1]
        chain = self._clean(chain, ov)
        if chain == self.chain and self.active is ov:
            return  # giữ nguyên cấp người dùng đã chọn bằng con lăn
        self.chain = chain
        self.level = self._default_level(ov.clip(scrollable) if scrollable else None)
        self._set_current(ov)

    @staticmethod
    def _inside(r, pt) -> bool:
        return r[0] <= pt[0] < r[2] and r[1] <= pt[1] < r[3]

    def _clean(self, chain, ov):
        out = []
        for r in chain:
            c = ov.clip(r)
            if c[2] - c[0] < 20 or c[3] - c[1] < 20:
                continue
            if out and out[-1] == c:
                continue
            out.append(c)
        # Bỏ khung trùng nguyên màn hình ở cuối (desktop gốc) nếu còn lựa chọn khác.
        full = (ov.px, ov.py, ov.px + ov.pw, ov.py + ov.ph)
        while len(out) > 1 and out[-1] == full and out[-2] != full:
            out.pop()
        return out

    def _default_level(self, scrollable=None) -> int:
        # Ưu tiên vùng cuộn được nhỏ nhất dưới con trỏ (khung console, nội dung trang).
        if scrollable in self.chain:
            return self.chain.index(scrollable)
        for i, r in enumerate(self.chain):
            if r[2] - r[0] >= MIN_AUTO_W and r[3] - r[1] >= MIN_AUTO_H:
                return i
        return max(0, len(self.chain) - 1)

    def _set_current(self, ov) -> None:
        self.current = self.chain[self.level] if self.chain else None
        prev, self.active = self.active, ov
        for o in {prev, ov} - {None}:
            o.update()

    def step_level(self, delta: int) -> None:
        if not self.chain or self.active is None:
            return
        self.level = min(len(self.chain) - 1, max(0, self.level + delta))
        self._set_current(self.active)


class RegionBorder(QWidget):
    """Viền đỏ quanh vùng đang chụp; không nhận chuột và không lọt vào ảnh chụp."""

    PAD = 3

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.color = QColor(255, 60, 60)

    def show_for(self, rect, color=None) -> None:
        if color:
            self.color = QColor(color)
        l, t, r, b = rect
        cx, cy = (l + r) // 2, (t + b) // 2
        screen = QGuiApplication.primaryScreen()
        for s in QGuiApplication.screens():
            x, y, w, h = screen_phys_rect(s)
            if x <= cx < x + w and y <= cy < y + h:
                screen = s
                break
        x, y, _, _ = screen_phys_rect(screen)
        dpr = screen.devicePixelRatio()
        g = screen.geometry()
        pad = self.PAD
        geo = QRect(
            g.x() + int((l - x) / dpr) - pad,
            g.y() + int((t - y) / dpr) - pad,
            int(-(-(r - l) // dpr)) + 2 * pad + 1,
            int(-(-(b - t) // dpr)) + 2 * pad + 1,
        )
        self.setGeometry(geo)
        outer = QRegion(0, 0, geo.width(), geo.height())
        inner = QRegion(pad - 1, pad - 1, geo.width() - 2 * pad + 2, geo.height() - 2 * pad + 2)
        self.setMask(outer.subtracted(inner))
        self.show()
        pu.exclude_from_capture(int(self.winId()))
        self.update()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), self.color)
