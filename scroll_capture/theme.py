"""Giao diện: màu, stylesheet và biểu tượng ứng dụng."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACCENT = "#2563eb"
DANGER = "#dc2626"

STYLE = """
QWidget { font-family: "Segoe UI", "Inter", "DejaVu Sans", sans-serif; font-size: 10pt; color: #1f2937; }
QMainWindow, QDialog, #root { background: #f3f4f6; }
#title { font-size: 14pt; font-weight: 600; color: #111827; }
#subtitle { color: #6b7280; font-size: 9pt; }
#card { background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; }
#stepTitle { font-weight: 600; color: #111827; }
#hint, #meta { color: #6b7280; font-size: 9pt; }
#warn { color: #92400e; background: #fef3c7; border: 1px solid #fde68a; border-radius: 6px; padding: 6px 8px; font-size: 9pt; }
#note { color: #1f2937; background: #ffffff; border: 1px solid #e5e7eb; border-radius: 6px; padding: 6px 8px; font-size: 9pt; }
#pill { border-radius: 10px; padding: 3px 10px; font-size: 9pt; font-weight: 600; background: #e5e7eb; color: #374151; }
#pill[state="ready"] { background: #dbeafe; color: #1d4ed8; }
#pill[state="busy"] { background: #dcfce7; color: #15803d; }
QPushButton { background: #ffffff; border: 1px solid #d1d5db; border-radius: 7px; padding: 8px 12px; }
QPushButton:hover { background: #f9fafb; border-color: #9ca3af; }
QPushButton:pressed { background: #e5e7eb; }
QPushButton:focus { border-color: #2563eb; }
QPushButton:disabled { color: #9ca3af; background: #f3f4f6; border-color: #e5e7eb; }
QPushButton[kind="primary"] { background: #2563eb; border-color: #2563eb; color: #ffffff; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: #1d4ed8; border-color: #1d4ed8; }
QPushButton[kind="primary"]:pressed { background: #1e40af; }
QPushButton[kind="primary"]:disabled { background: #bfdbfe; border-color: #bfdbfe; color: #ffffff; }
QPushButton[kind="danger"] { background: #dc2626; border-color: #dc2626; color: #ffffff; font-weight: 600; }
QPushButton[kind="danger"]:hover { background: #b91c1c; border-color: #b91c1c; }
QPushButton[kind="danger"]:disabled { background: #f3f4f6; border-color: #e5e7eb; color: #9ca3af; }
QScrollArea { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 8px; }
#preview { background: #f9fafb; color: #9ca3af; padding: 4px; }
QPlainTextEdit { background: #ffffff; border: 1px solid #d1d5db; border-radius: 8px; padding: 6px;
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace; }
QToolTip { background: #111827; color: #ffffff; border: none; padding: 4px 6px; }
"""


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = size / 64
        bg = QPainterPath()
        bg.addRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 14 * s, 14 * s)
        p.fillPath(bg, QColor(ACCENT))
        pen = QPen(QColor("#ffffff"), max(1.5, 4 * s))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        # khung vùng chọn và mũi tên cuộn xuống
        p.drawRoundedRect(QRectF(16 * s, 12 * s, 32 * s, 24 * s), 4 * s, 4 * s)
        p.drawLine(int(32 * s), int(42 * s), int(32 * s), int(53 * s))
        p.drawPolyline([_pt(25, 47, s), _pt(32, 54, s), _pt(39, 47, s)])
        p.end()
        icon.addPixmap(pm)
    return icon


def _pt(x: float, y: float, s: float):
    from PySide6.QtCore import QPointF

    return QPointF(x * s, y * s)
