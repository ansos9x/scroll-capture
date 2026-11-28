import numpy as np

from scroll_capture.ocr import _tiles


def test_tiles_respect_max_dimension():
    img = np.zeros((9000, 1200, 3), np.uint8)
    tiles = _tiles(img, 4096)
    assert all(max(t.shape[:2]) <= 4096 for t in tiles)
    assert sum(t.shape[0] for t in tiles) == 9000 * 2
    wide = np.zeros((300, 6000, 3), np.uint8)
    assert all(max(t.shape[:2]) <= 4096 for t in _tiles(wide, 4096))
