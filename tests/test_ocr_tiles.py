import numpy as np

from scroll_capture.ocr import _tiles


def test_tiles_respect_max_dimension():
    img = np.zeros((9000, 1200, 3), np.uint8)
    tiles = _tiles(img, 4096)
    assert all(max(t.shape[:2]) <= 4096 for t in tiles)
    assert sum(t.shape[0] for t in tiles) == 9000 * 2
    wide = np.zeros((300, 6000, 3), np.uint8)
    assert all(max(t.shape[:2]) <= 4096 for t in _tiles(wide, 4096))


def test_group_words_rebuilds_console_lines():
    from scroll_capture.ocr import group_words

    words = []
    for i in range(3):
        y = 10 + i * 20
        words.append((200, y + 1, 150, 12, f"value={i}"))
        words.append((10, y, 40, 12, "LINE"))
        words.append((70, y - 1, 40, 12, f"ØØØ{'I' if i == 1 else i}"))
    assert group_words(words) == ["LINE 0000 value=0", "LINE 0001 value=1", "LINE 0002 value=2"]


def test_nest_chain_clips_children_to_parents():
    from scroll_capture.platform_util import nest_chain

    chain = [(100, 150, 500, 9000), (90, 100, 600, 700), (0, 0, 550, 800)]
    assert nest_chain(chain) == [(100, 150, 500, 700), (90, 100, 550, 700), (0, 0, 550, 800)]
