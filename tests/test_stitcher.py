import numpy as np
import cv2
import pytest

from scroll_capture.stitcher import Stitcher
from scroll_capture.export import split_rows, save_pdf, save_png


def make_page(height=4000, width=600, similar=False, seed=0):
    rng = np.random.default_rng(seed)
    page = np.full((height, width, 3), 20, np.uint8)
    y, i = 10, 0
    while y < height - 20:
        if similar:
            text = f"[INFO] 2026-11-28 step {i:05d} completed ok"
        else:
            text = "".join(rng.choice(list("abcdefghij klmnop 0123456789"), 45))
        cv2.putText(page, text, (8, y + 12), cv2.FONT_HERSHEY_PLAIN, 1.0, (200, 220, 200), 1)
        y += 18
        i += 1
    return page


def view(page, y, h=500, header=None, footer=None, scrollbar=True):
    f = page[y : y + h].copy()
    if scrollbar:
        f[:, -12:] = 60
        t = int(y / page.shape[0] * h)
        f[t : t + 40, -12:] = 180
    if header is not None:
        f[: header.shape[0]] = header
    if footer is not None:
        f[-footer.shape[0] :] = footer
    return f


def run(page, offsets, **kw):
    s = Stitcher()
    statuses = [s.add(view(page, y, **kw))["status"] for y in offsets]
    return s, statuses


@pytest.mark.parametrize("similar", [False, True])
def test_scroll_down_reconstructs_page(similar):
    page = make_page(similar=similar)
    offsets = [0, 120, 120, 390, 397, 700, 1100, 1100, 1450]
    s, statuses = run(page, offsets, scrollbar=False)
    assert "gap" not in statuses
    out = s.image()
    assert out.shape[0] == 1450 + 500
    assert np.array_equal(out, page[: 1950])


def test_scrollbar_is_tolerated():
    page = make_page()
    s, statuses = run(page, [0, 200, 450, 800])
    assert "gap" not in statuses
    out = s.image()
    assert out.shape[0] == 1300
    assert np.array_equal(out[:, :-12], page[:1300, :-12])


def test_fixed_header_and_footer():
    page = make_page()
    header = np.full((40, 600, 3), 90, np.uint8)
    cv2.putText(header, "HEADER", (8, 28), cv2.FONT_HERSHEY_PLAIN, 1.5, (255, 255, 255), 2)
    footer = np.full((30, 600, 3), 50, np.uint8)
    cv2.putText(footer, "footer", (8, 20), cv2.FONT_HERSHEY_PLAIN, 1.2, (255, 255, 0), 1)
    offsets = [0, 150, 420, 800]
    s, statuses = run(page, offsets, header=header, footer=footer, scrollbar=False)
    assert "gap" not in statuses
    out = s.image()
    assert out.shape[0] == 800 + 500
    assert np.array_equal(out[:40], header)
    assert np.array_equal(out[-30:], footer)
    assert np.array_equal(out[40:-30], page[40 : 800 + 470])


def test_scroll_up_and_back():
    page = make_page()
    s, statuses = run(page, [600, 900, 500, 300, 700, 1000], scrollbar=False)
    assert "gap" not in statuses
    assert np.array_equal(s.image(), page[300:1500])


def test_gap_when_no_overlap():
    page = make_page()
    s, statuses = run(page, [0, 100, 2000], scrollbar=False)
    assert statuses[-1] == "gap"
    # Một hàng trống ở mép có thể bị tính vào dải đứng yên tuỳ phiên bản thư viện.
    assert len(s.gaps) == 1 and 598 <= s.gaps[0] <= 600
    assert 1098 <= s.image().shape[0] <= 1100


def test_console_fills_in_place_then_scrolls():
    h, w = 400, 600
    lines = []
    frames = []
    for i in range(40):
        lines.append(f"$ output line number {i} value {i * 7919 % 1000}")
        f = np.full((h, w, 3), 0, np.uint8)
        shown = lines[-20:]
        for k, t in enumerate(shown):
            cv2.putText(f, t, (6, k * 20 + 15), cv2.FONT_HERSHEY_PLAIN, 1.0, (220, 220, 220), 1)
        frames.append(f)
    s = Stitcher()
    statuses = [s.add(f)["status"] for f in frames]
    assert "gap" not in statuses
    out = s.image()
    assert out.shape[0] == 40 * 20
    assert np.array_equal(out[-h:], frames[-1])
    assert np.array_equal(out[:h], frames[19])


def test_split_and_export(tmp_path):
    page = make_page(height=3000)
    cuts = split_rows(page, 849)
    assert cuts[0][0] == 0 and cuts[-1][1] == 3000
    assert all(a[1] == b[0] for a, b in zip(cuts, cuts[1:]))
    assert all(0 < y1 - y0 <= 849 for y0, y1 in cuts)
    n = save_pdf(page, str(tmp_path / "a.pdf"))
    assert n == len(split_rows(page, round(600 * 297 / 210)))
    assert (tmp_path / "a.pdf").read_bytes().startswith(b"%PDF")
    save_png(page, str(tmp_path / "a.png"))
    assert np.array_equal(cv2.imread(str(tmp_path / "a.png")), page)


def test_horizontal_bands_scroll():
    rng = np.random.default_rng(3)
    page = np.zeros((3000, 400, 3), np.uint8)
    y = 0
    while y < 3000:
        step = int(rng.integers(8, 40))
        page[y : y + step] = rng.integers(0, 255, 3)
        y += step
    s, statuses = run(page, [0, 150, 420, 700], scrollbar=False)
    assert "gap" not in statuses
    assert np.array_equal(s.image(), page[:1200])
