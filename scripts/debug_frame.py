"""Dump per-card crops and matcher scores for one frame."""

from __future__ import annotations

import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402
from src.skin import SkinMatcher  # noqa: E402


def main():
    path = sys.argv[1]
    out_dir = os.path.join(ROOT, "outputs", "debug_cards")
    os.makedirs(out_dir, exist_ok=True)
    img = imread(path)
    det = detect_grid(img)
    if det is None:
        print("grid=None")
        return
    s = det.scale
    ih, iw = img.shape[:2]
    cards = []
    boxes = []
    for i, (x1, y1, x2, y2) in enumerate(det.boxes):
        x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
        x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
        x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
        cards.append(img[y1:y2, x1:x2])
        boxes.append((x1, y1, x2, y2))
    refs = []
    for p in sorted(
        os.path.join(ROOT, "data", "skins", f)
        for f in os.listdir(os.path.join(ROOT, "data", "skins"))
        if f.endswith("_ref.png")
    ):
        name = os.path.basename(p).replace("_ref.png", "").split("_", 1)[1]
        refs.append((name, imread(p)))
    matcher = SkinMatcher(refs)

    for i, (card, box) in enumerate(zip(cards, boxes)):
        f = card[: max(1, int(round(card.shape[0] * 0.75)))]
        res = matcher.match_card(f, inset=0.02)
        print(
            f"card {i}: box={box} best={res[0].name} inl={res[0].inliers} "
            f"second={res[1].name} inl2={res[1].inliers}"
        )
        imwrite(os.path.join(out_dir, f"card_{i:02d}.jpg"), card)


if __name__ == "__main__":
    main()
