"""Cửa sổ chính và vòng lặp chụp."""
from __future__ import annotations

import os
import sys
import threading
import time

import numpy as np
from PySide6.QtCore import QAbstractNativeEventFilter, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import __version__, export, ocr
from . import platform_util as pu
from .overlay import RegionBorder, RegionSelector, np_to_qimage, screen_phys_rect
from .stitcher import Stitcher

TICK_MS = 100
UNSTABLE_TIMEOUT = 0.7
AUTO_SETTLE_TIMEOUT = 1.2
AUTO_END_REPEATS = 3
PREVIEW_ROWS = 3000
HK_SELECT, HK_TOGGLE, HK_AUTO = 1, 2, 3


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            hid = pu.hotkey_id_from_msg(message)
            if hid is not None:
                self.callback(hid)
                return True, 0
        return False, 0


class TextDialog(QDialog):
    def __init__(self, parent, text: str):
        super().__init__(parent)
        self.setWindowTitle("Văn bản OCR")
        self.resize(720, 520)
        self.edit = QPlainTextEdit(text)
        self.edit.setObjectName("ocrText")
        copy_btn = QPushButton("Sao chép")
        save_btn = QPushButton("Lưu .txt…")
        close_btn = QPushButton("Đóng")
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.edit.toPlainText()))
        save_btn.clicked.connect(self._save)
        close_btn.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(copy_btn)
        row.addWidget(save_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        lay = QVBoxLayout(self)
        lay.addWidget(self.edit)
        lay.addLayout(row)

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Lưu văn bản", "ocr.txt", "Văn bản (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.edit.toPlainText())


class MainWindow(QMainWindow):
    ocr_done = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Scroll Capture {__version__}")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(460, 620)

        self.region: tuple[int, int, int, int] | None = None  # l, t, r, b vật lý
        self.stitcher = Stitcher()
        self.mode = "idle"  # idle | follow | auto
        self.sct = pu.new_screen_grabber()
        self.last_seen: np.ndarray | None = None
        self.last_done: np.ndarray | None = None
        self.unstable_since = 0.0
        self.auto_same = 0
        self.auto_notches = 1
        self.last_added = 0
        self.auto_waiting = False
        self.was_minimized_by_app = False

        self.selector = RegionSelector()
        self.selector.selected.connect(self._on_selected)
        self.border = RegionBorder()
        self.timer = QTimer(self)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self._tick)
        self.ocr_done.connect(self._on_ocr_done)

        self.btn_select = QPushButton("1. Chọn vùng  (Ctrl+Shift+A)")
        self.btn_follow = QPushButton("2a. Theo dõi khi tôi cuộn  (Ctrl+Shift+S)")
        self.btn_auto = QPushButton("2b. Tự cuộn chụp hết  (Ctrl+Shift+D)")
        self.btn_stop = QPushButton("Dừng  (Ctrl+Shift+S)")
        self.btn_save = QPushButton("Lưu PNG / PDF…")
        self.btn_copy = QPushButton("Sao chép ảnh")
        self.btn_ocr = QPushButton("Trích văn bản (OCR)")
        self.btn_clear = QPushButton("Xóa ảnh")
        for name, b in (
            ("btnSelect", self.btn_select), ("btnFollow", self.btn_follow), ("btnAuto", self.btn_auto),
            ("btnStop", self.btn_stop), ("btnSave", self.btn_save), ("btnCopy", self.btn_copy),
            ("btnOcr", self.btn_ocr), ("btnClear", self.btn_clear),
        ):
            b.setObjectName(name)
        self.btn_select.clicked.connect(self.select_region)
        self.btn_follow.clicked.connect(lambda: self.start("follow"))
        self.btn_auto.clicked.connect(lambda: self.start("auto"))
        self.btn_stop.clicked.connect(self.stop)
        self.btn_save.clicked.connect(self.save)
        self.btn_copy.clicked.connect(self.copy_image)
        self.btn_ocr.clicked.connect(self.run_ocr)
        self.btn_clear.clicked.connect(self.clear)

        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.preview = QLabel("Chưa có ảnh")
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.preview)

        grid = QGridLayout()
        grid.addWidget(self.btn_select, 0, 0, 1, 2)
        grid.addWidget(self.btn_follow, 1, 0, 1, 2)
        grid.addWidget(self.btn_auto, 2, 0, 1, 2)
        grid.addWidget(self.btn_stop, 3, 0, 1, 2)
        grid.addWidget(self.btn_save, 4, 0)
        grid.addWidget(self.btn_copy, 4, 1)
        grid.addWidget(self.btn_ocr, 5, 0)
        grid.addWidget(self.btn_clear, 5, 1)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.addLayout(grid)
        lay.addWidget(self.status)
        lay.addWidget(self.scroll, 1)
        self.setCentralWidget(root)

        self.hotkey_filter = _HotkeyFilter(self._on_hotkey)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        self.hotkeys = {HK_SELECT: "A", HK_TOGGLE: "S", HK_AUTO: "D"}
        self.hotkey_failed = pu.register_hotkeys(self.hotkeys) if pu.IS_WIN else []
        self._refresh()

    # -- trạng thái -------------------------------------------------------
    def _refresh(self, note: str = "") -> None:
        busy = self.mode != "idle"
        has_img = self.stitcher.height > 0
        self.btn_select.setEnabled(not busy)
        self.btn_follow.setEnabled(not busy and self.region is not None)
        self.btn_auto.setEnabled(not busy and self.region is not None)
        self.btn_stop.setEnabled(busy)
        for b in (self.btn_save, self.btn_copy, self.btn_ocr, self.btn_clear):
            b.setEnabled(not busy and has_img)
        parts = []
        if self.region:
            l, t, r, b = self.region
            parts.append(f"Vùng: {r - l}×{b - t} tại ({l}, {t})")
        else:
            parts.append("Chưa chọn vùng.")
        parts.append({"idle": "Đang nghỉ", "follow": "ĐANG THEO DÕI CUỘN", "auto": "ĐANG TỰ CUỘN"}[self.mode])
        if has_img:
            parts.append(f"Ảnh ghép cao {self.stitcher.height}px, {self.stitcher.frames} khung hình")
        if self.stitcher.gaps:
            parts.append(f"⚠ {len(self.stitcher.gaps)} chỗ cuộn quá nhanh, có thể thiếu nội dung")
        if self.hotkey_failed:
            parts.append("⚠ Một số phím tắt đã bị ứng dụng khác chiếm")
        if note:
            parts.append(note)
        self.status.setText("  •  ".join(parts))

    def _on_hotkey(self, hid: int) -> None:
        if hid == HK_SELECT and self.mode == "idle":
            self.select_region()
        elif hid == HK_TOGGLE:
            self.stop() if self.mode != "idle" else self.start("follow")
        elif hid == HK_AUTO and self.mode == "idle":
            self.start("auto")

    # -- chọn vùng ----------------------------------------------------------
    def select_region(self) -> None:
        if self.mode != "idle" or self.selector.overlays:
            return
        self.border.hide()
        self.hide()
        QTimer.singleShot(250, self.selector.start)

    def _on_selected(self, rect) -> None:
        self.show()
        self.raise_()
        if rect:
            region = tuple(int(v) for v in rect)
            if region != self.region and self.stitcher.height:
                answer = QMessageBox.question(
                    self, "Vùng mới", "Chọn vùng mới sẽ xóa ảnh đang ghép chưa lưu. Tiếp tục?"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    region = self.region
                else:
                    self.stitcher.reset()
                    self._update_preview()
            self.region = region
        if self.region:
            self.border.show_for(self.region, "#3c8cff")
        self._refresh()

    # -- chụp ---------------------------------------------------------------
    def _grab(self) -> np.ndarray:
        l, t, r, b = self.region
        shot = self.sct.grab({"left": l, "top": t, "width": r - l, "height": b - t})
        return np.asarray(shot)[:, :, :3].copy()

    def _phys_to_logical_rect(self) -> QRect:
        l, t, r, b = self.region
        for s in QGuiApplication.screens():
            x, y, w, h = screen_phys_rect(s)
            if x <= l < x + w and y <= t < y + h:
                d, g = s.devicePixelRatio(), s.geometry()
                return QRect(
                    g.x() + int((l - x) / d), g.y() + int((t - y) / d), int((r - l) / d), int((b - t) / d)
                )
        return QRect(l, t, r - l, b - t)

    def start(self, mode: str) -> None:
        if self.mode != "idle" or self.region is None:
            return
        if self.stitcher.height and self.stitcher._first is not None:
            l, t, r, b = self.region
            if self.stitcher._first.shape[:2] != (b - t, r - l):
                self.stitcher.reset()
        self.was_minimized_by_app = False
        if self.frameGeometry().intersects(self._phys_to_logical_rect()):
            self.showMinimized()
            self.was_minimized_by_app = True
        self.mode = mode
        self.last_seen = self.last_done = None
        self.unstable_since = time.monotonic()
        self.border.show_for(self.region, "#ff3c3c")
        self.auto_same = 0
        self.auto_waiting = False
        if mode == "auto":
            l, t, r, b = self.region
            self.auto_notches = 1
            cx, cy = pu.cursor_pos()
            if not (l <= cx < r and t <= cy < b) or self.was_minimized_by_app:
                pu.move_cursor((l + r) // 2, (t + b) // 2)
        self._refresh()
        QTimer.singleShot(300 if self.was_minimized_by_app else 0, self.timer.start)

    def stop(self, note: str = "") -> None:
        if self.mode == "idle":
            return
        self.timer.stop()
        self.mode = "idle"
        if self.region:
            self.border.show_for(self.region, "#3c8cff")
        if self.was_minimized_by_app:
            self.showNormal()
        self.raise_()
        self._update_preview()
        self._refresh(note)

    def _process(self, frame: np.ndarray) -> str:
        res = self.stitcher.add(frame)
        self.last_done = frame
        self.last_added = res["added"]
        if res["status"] != "same":
            self._update_preview()
            self._refresh()
        if self.stitcher.full:
            self.stop("Đã đạt chiều cao tối đa, tự dừng.")
        return res["status"]

    def _tick(self) -> None:
        if self.mode == "idle":
            return
        try:
            frame = self._grab()
        except Exception as exc:  # vùng chụp không còn hợp lệ
            self.stop(f"Lỗi chụp màn hình: {exc}")
            return
        now = time.monotonic()
        stable = self.last_seen is not None and np.array_equal(frame, self.last_seen)
        if not stable:
            self.last_seen = frame
        if self.mode == "follow":
            if self.last_done is None and not self.was_minimized_by_app:
                # Console đang chạy: lấy ngay khung đầu, không chờ đứng yên.
                self._process(frame)
            elif stable:
                self.unstable_since = now
                if self.last_done is None or not np.array_equal(frame, self.last_done):
                    self._process(frame)
            elif now - self.unstable_since > UNSTABLE_TIMEOUT:
                self.unstable_since = now
                self._process(frame)
            return
        # auto
        if not stable and now - self.unstable_since < AUTO_SETTLE_TIMEOUT:
            return
        if self.auto_waiting and stable and now - self.unstable_since < 0.25:
            return  # chờ thêm một nhịp cho cuộn mượt bắt đầu
        status = self._process(frame)
        if self.mode != "auto":
            return
        if self.auto_waiting:
            if self.last_added == 0:  # "same" hoặc chỉ đổi tại chỗ (animation)
                self.auto_same += 1
            else:
                self.auto_same = 0
            if status == "gap":
                self.auto_notches = 1
            elif status == "appended" and self.last_added > 0:
                # Điều chỉnh để mỗi bước cuộn khoảng 45% chiều cao phần nội dung.
                per_notch = self.last_added / self.auto_notches
                target = 0.45 * self.stitcher.body_height / per_notch
                self.auto_notches = int(min(10, max(1, min(target, self.auto_notches * 2))))
            if self.auto_same >= AUTO_END_REPEATS:
                self.stop("Đã cuộn tới cuối.")
                return
        l, t, r, b = self.region
        cx, cy = pu.cursor_pos()
        if not (l <= cx < r and t <= cy < b):
            pu.move_cursor((l + r) // 2, (t + b) // 2)
        pu.send_wheel(-self.auto_notches)
        self.auto_waiting = True
        self.unstable_since = now

    # -- kết quả --------------------------------------------------------------
    def _update_preview(self) -> None:
        tail = self.stitcher.tail(PREVIEW_ROWS)
        if tail is None or tail.shape[0] == 0:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Chưa có ảnh")
            return
        pm = QPixmap.fromImage(np_to_qimage(tail))
        width = max(200, self.scroll.viewport().width() - 8)
        if pm.width() > width:
            pm = pm.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(pm)
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()))

    def clear(self) -> None:
        self.stitcher.reset()
        self._update_preview()
        self._refresh()

    def save_to(self, path: str) -> str:
        img = self.stitcher.image()
        if path.lower().endswith(".pdf"):
            pages = export.save_pdf(img, path)
            return f"Đã lưu PDF {pages} trang: {path}"
        if not path.lower().endswith(".png"):
            path += ".png"
        export.save_png(img, path)
        return f"Đã lưu PNG: {path}"

    def save(self) -> None:
        if not self.stitcher.height:
            return
        name = time.strftime("scroll-capture-%Y%m%d-%H%M%S")
        path, chosen = QFileDialog.getSaveFileName(
            self, "Lưu ảnh ghép", name, "Ảnh PNG (*.png);;PDF nhiều trang (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith((".png", ".pdf")):
            path += ".pdf" if "pdf" in chosen.lower() else ".png"
            if os.path.exists(path):
                answer = QMessageBox.question(
                    self, "Ghi đè file?", f"{path} đã tồn tại. Ghi đè?"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        try:
            self._refresh(self.save_to(path))
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi lưu file", str(exc))

    def copy_image(self) -> None:
        img = self.stitcher.image()
        if img is not None:
            QGuiApplication.clipboard().setImage(np_to_qimage(img))
            self._refresh("Đã sao chép ảnh vào clipboard.")

    def run_ocr(self) -> None:
        img = self.stitcher.image()
        if img is None:
            return
        self.btn_ocr.setEnabled(False)
        self._refresh("Đang nhận dạng văn bản…")

        def work():
            try:
                self.ocr_done.emit(ocr.ocr_image(img), None)
            except Exception as exc:
                self.ocr_done.emit(None, exc)

        threading.Thread(target=work, daemon=True).start()

    def _on_ocr_done(self, text, error) -> None:
        self._refresh()
        if error is not None:
            QMessageBox.warning(self, "OCR", str(error))
            return
        TextDialog(self, text).exec()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.mode == "idle":
            self._update_preview()

    def closeEvent(self, e):
        self.timer.stop()
        self.border.close()
        pu.unregister_hotkeys(self.hotkeys)
        super().closeEvent(e)


def selftest(out_path: str) -> int:
    """Kiểm tra nhanh bản đóng gói: ghép ảnh, xuất file, OCR, nhận diện cửa sổ."""
    import tempfile
    import traceback

    import cv2

    lines, ok = [], True

    def step(name, fn):
        nonlocal ok
        result = []

        def work():
            try:
                result.append(f"OK   {name}: {fn()}")
            except Exception:
                result.append(f"FAIL {name}: {traceback.format_exc()}")

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(60)
        line = result[0] if result else f"FAIL {name}: quá 60 giây không phản hồi"
        ok = ok and line.startswith("OK")
        lines.append(line)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    page = np.full((1500, 900, 3), 255, np.uint8)
    for i in range(60):
        cv2.putText(page, f"Scroll Capture line {i:03d} hello world", (10, 22 + i * 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    st = Stitcher()

    def stitch():
        for y in (0, 200, 450, 700, 1000):
            st.add(page[y : y + 500])
        assert np.array_equal(st.image(), page), "ảnh ghép sai"
        return st.height

    def exports():
        d = tempfile.mkdtemp()
        export.save_png(st.image(), os.path.join(d, "a.png"))
        return f"pdf pages={export.save_pdf(st.image(), os.path.join(d, 'a.pdf'))}"

    def do_ocr():
        text = ocr.ocr_image(page)
        assert "hello world" in text.lower(), text[:200]
        return f"{len(text.splitlines())} lines; first={text.splitlines()[0]!r}"

    def grab():
        g = pu.new_screen_grabber()
        return np.asarray(g.grab(g.monitors[0])).shape

    step("stitch", stitch)
    step("export", exports)
    step("ocr", do_ocr)
    step("screen grab", grab)
    step("top windows", lambda: len(pu.list_top_windows()))
    step("element chain", lambda: pu.element_chain_at(200, 200)[:3])
    os._exit(0 if ok else 1)  # không chờ luồng bị treo


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2])
    app = QApplication(sys.argv)
    app.setApplicationName("Scroll Capture")
    win = MainWindow()
    win.show()
    return app.exec()
