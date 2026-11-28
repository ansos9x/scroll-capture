"""So sánh các cách tiền xử lý OCR: python scripts/ocr_eval.py anh.png mong_doi.txt"""
import itertools
import sys
from collections import Counter

import cv2

sys.path.insert(0, ".")
from scroll_capture.ocr import ocr_image  # noqa: E402


def score(text: str, expected: list[str]) -> tuple[int, int]:
    got = Counter(line.rstrip() for line in text.splitlines())
    loose = Counter("".join(line.split()) for line in text.splitlines())
    exact = sum(1 for e in expected if got[e.rstrip()] > 0)
    nospace = sum(1 for e in expected if loose["".join(e.split())] > 0)
    return exact, nospace


def main() -> None:
    img = cv2.imread(sys.argv[1])
    expected = [line for line in open(sys.argv[2], encoding="utf-8").read().splitlines() if line.strip()]
    print(f"{sys.argv[1]}: {img.shape[1]}x{img.shape[0]}, {len(expected)} expected lines")
    for scale, invert, lang in itertools.product(
        (2.0, 2.5, 3.0, (2.0, 3.0), (3.0, 2.0), (2.0, 2.5, 3.0), (2.0, 3.0, 4.0)), (None,), (None,)
    ):
        try:
            text = ocr_image(img, scale=scale, invert=invert, lang=lang)
        except Exception as exc:  # noqa: BLE001
            print(f"scale={scale} invert={invert} lang={lang}: ERROR {exc}")
            continue
        exact, loose = score(text, expected)
        print(f"scale={scale} invert={'auto' if invert is None else 'off'} lang={lang or 'profile'}: "
              f"exact {exact}/{len(expected)}, ignoring spaces {loose}/{len(expected)}")
        tag = f"{str(scale).replace(", ", "+").strip("()")}_{'auto' if invert is None else 'off'}_{lang or 'profile'}"
        with open(f"{sys.argv[1]}.{tag}.txt", "w", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    main()
