import numpy as np

from scroll_capture.ocr import _tiles


def test_tiles_respect_max_dimension():
    img = np.zeros((9000, 1200, 3), np.uint8)
    tiles = _tiles(img, 4096)
    assert all(max(t.shape[:2]) <= 4096 for t, _, _ in tiles)
    assert sum(t.shape[0] for t, _, _ in tiles) == 9000 * 2
    assert [y for _, y, _ in tiles][0] == 0
    wide = np.zeros((300, 6000, 3), np.uint8)
    assert all(max(t.shape[:2]) <= 4096 for t, _, _ in _tiles(wide, 4096))


def test_group_words_rebuilds_console_lines():
    from scroll_capture.ocr import group_words

    words = []
    for i in range(3):
        y = 10 + i * 20
        words.append((120, y + 1, 79, 12, f"value={i}Ø7"))
        words.append((10, y, 39, 12, "LINE"))
        words.append((60, y - 1, 39, 12, f"ØØØ{'I' if i == 1 else i}"))
    assert group_words(words) == ["LINE 0000  value=007", "LINE 0001  value=107", "LINE 0002  value=207"]


def test_group_words_joins_split_tokens_and_keeps_indent():
    from scroll_capture.ocr import group_words

    words = [(10, 10, 69, 12, "payload"), (80, 10, 49, 12, "=1212"), (30, 30, 19, 12, "ok"), (10, 50, 29, 12, "Ø12")]
    assert group_words(words) == ["payload=1212", "  ok", "Ø12"]


def test_nest_chain_clips_children_to_parents():
    from scroll_capture.platform_util import nest_chain

    chain = [(100, 150, 500, 9000), (90, 100, 600, 700), (0, 0, 550, 800)]
    assert nest_chain(chain, 0) == ([(100, 150, 500, 700), (90, 100, 550, 700), (0, 0, 550, 800)], (100, 150, 500, 700))


def test_merge_passes_picks_line_matching_column_shape():
    from scroll_capture.ocr import merge_passes

    good = [(20.0 * i, 12.0, f"LINE {i:04d} value={i}") for i in range(1, 9)]
    a = list(good)
    a[2] = (60.0, 12.0, "LINE      value=3")  # mất số
    b = [(cy + 1, h, line) for cy, h, line in good]
    b[5] = (121.0, 12.0, "LINE eøe6 value--6")
    assert merge_passes([a, b]) == [line for _, _, line in good]
    assert merge_passes([a]) == [line for _, _, line in a]


def test_merge_passes_matches_rows_despite_offset():
    from scroll_capture.ocr import merge_passes

    a = [(61.0 * i, 6.0, f"ROW {i:03d} item #{i}") for i in range(10)]
    b = [(cy + 9, h, " " + line) for cy, h, line in a]
    assert merge_passes([a, b]) == [line for _, _, line in a]
    extra = b + [(700.0, 6.0, "END")]
    assert merge_passes([a, extra])[-1] == "END"


def test_merge_passes_keeps_row_missed_by_first_pass():
    from scroll_capture.ocr import merge_passes

    full = [(20.0 * i, 12.0, f"ROW {i:03d} item") for i in range(8)]
    first = [r for r in full if r[0] != 60.0]
    second = [(cy + 8, h, line) for cy, h, line in full]
    assert merge_passes([first, second]) == [line for _, _, line in full]
