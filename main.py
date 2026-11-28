import os
import sys
import traceback


def _run() -> int:
    from scroll_capture.app import main

    return main()


if __name__ == "__main__":
    try:
        code = _run()
    except Exception:
        # Bản đóng gói không có console: ghi lỗi ra file thay vì hộp thoại treo.
        selftest = len(sys.argv) >= 3 and sys.argv[1] == "--selftest"
        log = sys.argv[2] if selftest else os.path.join(os.path.expanduser("~"), "ScrollCapture-error.log")
        with open(log, "a", encoding="utf-8") as f:
            f.write("FAIL startup: " + traceback.format_exc() + "\n")
        code = 1
    sys.exit(code)
