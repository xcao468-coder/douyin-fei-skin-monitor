"""Sweep reference/card art crops to reduce shared-badge false matches."""

from __future__ import annotations

import glob
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402
from src.skin import SkinMatcher  # noqa: E402

TRUE_INDEX = {
    "01_bipo_feiyin.png": 6,
    "02_xiujie_baizai.png": 6,
    "03_maigu_qian.png": 1,
    "04_xingjie_youxia.png": 6,
}


def crop_frac(img, frac):
    h = img.shape[0]
    return img[: max(1, int(round(h * frac)))]


def main():
    ref_paths = sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png")))
    raw_refs = []
    for path in ref_paths:
        base = os.path.basename(path).replace("_ref.png", "")
        name = base.split("_", 1)[1]
        raw_refs.append((name, imread(path)))

    frames = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        name = os.path.basename(path)
        img = imread(path)
        det = detect_grid(img)
        cards = []
        for x1, y1, x2, y2 in det.boxes:
            s = det.scale
            x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
            H, W = img.shape[:2]
            cards.append(
                img[
                    int(max(0, y1)) : int(min(H, y2)),
                    int(max(0, x1)) : int(min(W, x2)),
                ]
            )
        frames[name] = cards

    print(f"{'ref':>5} {'card':>5} | " + " | ".join(f"{n[:14]:>22}" for n in frames))
    for ref_frac in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        for card_frac in (1.0, 0.9, 0.8, 0.7, 0.6):
            refs = [(name, crop_frac(img, ref_frac)) for name, img in raw_refs]
            matcher = SkinMatcher(refs)
            row = []
            for frame_name, cards in frames.items():
                true_i = TRUE_INDEX[frame_name]
                scores = []
                for card in cards:
                    c = crop_frac(card, card_frac)
                    res = matcher.match_card(c, inset=0.02)
                    top = res[0]
                    second = res[1]
                    scores.append((top.inliers, top.name, second.inliers))
                true_score = scores[true_i]
                false_max = max(s for i, s in enumerate(scores) if i != true_i)
                # check the true skin also wins at the true card
                row.append(
                    f"{true_score[0]:4d}/{false_max[0]:3d} m{true_score[1][:5]}"
                )
            print(f"{ref_frac:5.2f} {card_frac:5.2f} | " + " | ".join(row))


if __name__ == "__main__":
    main()
