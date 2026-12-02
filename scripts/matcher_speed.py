"""Matcher accuracy vs. speed at several working heights."""

from __future__ import annotations

import glob
import os
import sys
import time

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402
from src.skin import SkinMatcher  # noqa: E402

TRUE = {
    "01_bipo_feiyin.png": (6, "bipo_feiyin"),
    "02_xiujie_baizai.png": (6, "xiujie_baizai"),
    "03_maigu_qian.png": (1, "maigu_qian"),
    "04_xingjie_youxia.png": (6, "xingjie_youxia"),
}


def crop_frac(img, frac):
    return img[: max(1, int(round(img.shape[0] * frac)))]


def cards_for(img):
    det = detect_grid(img)
    if det is None:
        return None
    s = det.scale
    ih, iw = img.shape[:2]
    cards = []
    for x1, y1, x2, y2 in det.boxes:
        x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
        x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
        x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
        cards.append(img[y1:y2, x1:x2])
    return cards


def main():
    ref_src = []
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png"))):
        name = os.path.basename(path).replace("_ref.png", "").split("_", 1)[1]
        ref_src.append((name, crop_frac(imread(path), 0.70)))

    frames = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        frames[os.path.basename(path)] = cards_for(imread(path))

    for work in (512, 384, 320, 256):
        t0 = time.perf_counter()
        matcher = SkinMatcher(ref_src, work_height=work)
        setup = time.perf_counter() - t0
        print(f"=== work_height={work} setup={setup*1000:.0f}ms")
        for name, cards in frames.items():
            if cards is None:
                print(f"  {name:<28} grid=None")
                continue
            true_idx, true_skin = TRUE[name]
            t = time.perf_counter()
            scores = []
            for card in cards:
                res = matcher.match_card(crop_frac(card, 0.75), inset=0.02)
                scores.append((res[0].inliers, res[0].name, res[1].inliers))
            dt = time.perf_counter() - t
            ti, tn, _ = scores[true_idx]
            false_max = max(v for i, (v, _, _) in enumerate(scores) if i != true_idx)
            ok = ti >= 30 and tn == true_skin and ti >= 3 * max(1, false_max)
            print(
                f"  {name:<28} true={ti:4d} {tn:<14} false_max={false_max:3d} "
                f"{dt*1000:5.0f}ms {'OK' if ok else 'FAIL'}"
            )


if __name__ == "__main__":
    main()
