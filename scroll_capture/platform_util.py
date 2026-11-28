"""Các phần phụ thuộc hệ điều hành: nhận diện cửa sổ, gửi lệnh cuộn, phím tắt."""
from __future__ import annotations

import ctypes
import os
import time
import shutil
import subprocess
import sys

IS_WIN = sys.platform == "win32"
Rect = tuple[int, int, int, int]  # left, top, right, bottom (pixel vật lý)

def nest_chain(chain: list[Rect], mark: int | None = None) -> tuple[list[Rect], Rect | None]:
    """Cắt mỗi khung theo khung cha (chuỗi đi từ nhỏ nhất đến ngoài cùng).

    Trả về chuỗi đã cắt và khung đã cắt của phần tử thứ `mark` (nếu còn)."""
    out: list[Rect] = []
    marked = None
    bound = None
    for i in range(len(chain) - 1, -1, -1):
        r = chain[i]
        if bound is not None:
            r = (max(r[0], bound[0]), max(r[1], bound[1]), min(r[2], bound[2]), min(r[3], bound[3]))
            if r[2] <= r[0] or r[3] <= r[1]:
                continue
        out.append(r)
        bound = r
        if i == mark:
            marked = r
    return out[::-1], marked


if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _LONG_PTR = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = _LONG_PTR
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, _LONG_PTR]
    user32.SetWindowLongPtrW.restype = _LONG_PTR
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
    ]

    GWL_EXSTYLE = -20
    WS_EX_TRANSPARENT = 0x20
    WS_EX_LAYERED = 0x80000
    WS_EX_TOOLWINDOW = 0x80
    GA_PARENT, GA_ROOT = 1, 2
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    DWMWA_CLOAKED = 14
    MOUSEEVENTF_WHEEL = 0x0800
    WM_HOTKEY = 0x0312
    MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x2, 0x4, 0x4000

    def _pid_of(hwnd) -> int:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _window_rect(hwnd, top_level: bool) -> Rect | None:
        r = wintypes.RECT()
        if top_level:
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
            )
            if hr == 0 and r.right > r.left:
                return (r.left, r.top, r.right, r.bottom)
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return (r.left, r.top, r.right, r.bottom)

    def _top_windows() -> list[tuple[int, Rect]]:
        out: list[tuple[int, Rect]] = []
        me = os.getpid()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            if _pid_of(hwnd) == me:
                return True
            if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT:
                return True  # lớp phủ cho chuột xuyên qua
            cloaked = wintypes.DWORD()
            dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
            if cloaked.value:
                return True
            r = _window_rect(hwnd, True)
            if r and r[2] - r[0] > 1 and r[3] - r[1] > 1:
                out.append((hwnd, r))
            return True

        user32.EnumWindows(cb, 0)
        return out

    def list_top_windows() -> list[Rect]:
        """Các cửa sổ đang hiển thị theo thứ tự z (trên cùng trước), bỏ qua tiến trình này."""
        return [r for _, r in _top_windows()]

    def set_click_through(hwnd: int, on: bool) -> None:
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        new = style | WS_EX_TRANSPARENT | WS_EX_LAYERED if on else style & ~WS_EX_TRANSPARENT
        if new != style:
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)

    def exclude_from_capture(hwnd: int) -> None:
        user32.SetWindowDisplayAffinity(hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE

    def _uia_chain(x: int, y: int, root) -> tuple[list[Rect], int | None]:
        """Chuỗi khung UI Automation và vị trí phần tử cuộn dọc được nhỏ nhất."""
        import uiautomation as auto

        ctrl = auto.ControlFromPoint(x, y)
        if ctrl is None or ctrl.ProcessId == os.getpid():
            return [], None
        # UI Automation đôi khi trả về phần tử của cửa sổ bị che phía sau.
        top = ctrl.GetTopLevelControl()
        if top is None or top.NativeWindowHandle != root:
            return [], None
        chain: list[Rect] = []
        scrollable = None
        start = ctrl
        while ctrl is not None and len(chain) < 40:
            r = ctrl.BoundingRectangle
            chain.append((r.left, r.top, r.right, r.bottom))
            if scrollable is None:
                try:
                    pattern = ctrl.GetPattern(auto.PatternId.ScrollPattern)
                    if pattern is not None and pattern.VerticallyScrollable:
                        scrollable = len(chain) - 1
                except Exception:
                    pass
            ctrl = ctrl.GetParentControl()
        try:
            below = _scrollable_below(start, x, y)
        except Exception:
            below = []
        if below:
            chain = below + chain
            scrollable = 0
        return chain, scrollable

    def _scrollable_below(ctrl, x: int, y: int, budget: float = 0.12) -> list[Rect]:
        """Đi xuống cây phần tử theo các khung chứa điểm (x, y) để tìm vùng cuộn dọc mà phép dò
        theo điểm bỏ sót (vd. phần trống của một khung cuộn trong trang web).
        Trả về các khung từ vùng cuộn tìm được lên tới ngay dưới ctrl; rỗng nếu không thấy."""
        import uiautomation as auto

        deadline = time.monotonic() + budget
        path: list[Rect] = []
        for _ in range(12):
            best, best_area = None, None
            child = ctrl.GetFirstChildControl()
            seen = 0
            while child is not None and seen < 200 and time.monotonic() < deadline:
                seen += 1
                r = child.BoundingRectangle
                area = (r.right - r.left) * (r.bottom - r.top)
                if r.left <= x < r.right and r.top <= y < r.bottom and (best is None or area < best_area):
                    best, best_area = child, area
                child = child.GetNextSiblingControl()
            if best is None:
                return []
            r = best.BoundingRectangle
            path.insert(0, (r.left, r.top, r.right, r.bottom))
            try:
                pattern = best.GetPattern(auto.PatternId.ScrollPattern)
                if pattern is not None and pattern.VerticallyScrollable:
                    return path
            except Exception:
                pass
            ctrl = best
        return []

    def _hwnd_chain(x: int, y: int, root) -> list[Rect]:
        hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
        if not hwnd or user32.GetAncestor(hwnd, GA_ROOT) != root:
            return []
        chain: list[Rect] = []
        while hwnd:
            r = _window_rect(hwnd, hwnd == root)
            if r:
                chain.append(r)
            if hwnd == root:
                break
            hwnd = user32.GetAncestor(hwnd, GA_PARENT)
        return chain

    def probe_at(x: int, y: int) -> tuple[list[Rect], Rect | None]:
        """Khung của phần tử dưới điểm (x, y), từ nhỏ nhất đến cửa sổ ngoài cùng,
        kèm khung của vùng cuộn dọc nhỏ nhất (nếu ứng dụng cho biết)."""
        # Cửa sổ trên cùng theo thứ tự z là chuẩn; mọi kết quả khác phải thuộc cửa sổ này.
        root, root_rect = next(
            ((h, r) for h, r in _top_windows() if r[0] <= x < r[2] and r[1] <= y < r[3]), (None, None)
        )
        if root is None:
            return [], None
        chain: list[Rect] = []
        scrollable = None
        try:
            chain, scrollable = _uia_chain(x, y, root)
        except Exception:
            chain, scrollable = [], None
        if not chain:
            try:
                chain = _hwnd_chain(x, y, root)
            except Exception:
                chain = []
        if not chain:
            chain = [root_rect]
        # Cửa sổ không có phần tử con (vd. cmd.exe): thêm vùng nội dung, bỏ thanh tiêu đề.
        client = _client_rect(root)
        c0 = chain[0]
        if (
            client
            and client != c0
            and client[0] <= x < client[2]
            and client[1] <= y < client[3]
            and c0[0] <= client[0] and c0[1] <= client[1] and c0[2] >= client[2] and c0[3] >= client[3]
        ):
            # Vùng cuộn được chính là khung cửa sổ (cmd.exe): vùng cần chụp là phần nội dung,
            # không gồm thanh tiêu đề.
            if scrollable is not None:
                scrollable = 0 if chain[scrollable] == c0 else scrollable + 1
            chain.insert(0, client)
        return nest_chain(chain, scrollable)

    def element_chain_at(x: int, y: int) -> list[Rect]:
        return probe_at(x, y)[0]

    def _client_rect(hwnd) -> Rect | None:
        r = wintypes.RECT()
        pt = wintypes.POINT(0, 0)
        if not user32.GetClientRect(hwnd, ctypes.byref(r)) or not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return None
        if r.right <= 0 or r.bottom <= 0:
            return None
        return (pt.x, pt.y, pt.x + r.right, pt.y + r.bottom)

    def send_wheel(notches: int) -> None:
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_uint32(notches * 120 & 0xFFFFFFFF), 0)

    def move_cursor(x: int, y: int) -> None:
        user32.SetCursorPos(x, y)

    def key_down(vk: int) -> bool:
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    def cursor_pos() -> tuple[int, int]:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def register_hotkeys(keys: dict[int, str]) -> list[int]:
        """keys: id -> chữ cái; đăng ký Ctrl+Shift+<chữ>. Trả về các id thất bại."""
        failed = []
        for hid, letter in keys.items():
            if not user32.RegisterHotKey(None, hid, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, ord(letter)):
                failed.append(hid)
        return failed

    def unregister_hotkeys(ids) -> None:
        for hid in ids:
            user32.UnregisterHotKey(None, hid)

    def hotkey_id_from_msg(message) -> int | None:
        msg = wintypes.MSG.from_address(int(message))
        return int(msg.wParam) if msg.message == WM_HOTKEY else None

else:

    def list_top_windows() -> list[Rect]:
        return []

    def set_click_through(hwnd: int, on: bool) -> None:
        pass

    def exclude_from_capture(hwnd: int) -> None:
        pass

    def probe_at(x: int, y: int) -> tuple[list[Rect], Rect | None]:
        return [], None

    def element_chain_at(x: int, y: int) -> list[Rect]:
        return []

    def key_down(vk: int) -> bool:
        return False

    def send_wheel(notches: int) -> None:
        if shutil.which("xdotool"):
            button = "5" if notches < 0 else "4"
            subprocess.run(["xdotool", "click", "--repeat", str(abs(notches)), button], check=False)

    def move_cursor(x: int, y: int) -> None:
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=False)

    def cursor_pos() -> tuple[int, int]:
        from PySide6.QtGui import QCursor

        p = QCursor.pos()
        return p.x(), p.y()

    def register_hotkeys(keys: dict[int, str]) -> list[int]:
        return list(keys)

    def unregister_hotkeys(ids) -> None:
        pass

    def hotkey_id_from_msg(message) -> int | None:
        return None


def new_screen_grabber():
    import mss

    factory = getattr(mss, "MSS", None) or mss.mss
    try:
        return factory()
    except Exception:
        if IS_WIN:
            raise
        return factory(backend="xlib")
