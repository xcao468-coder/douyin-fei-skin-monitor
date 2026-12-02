"""Stage timing for grid -> gate -> skin matching at stream resolutions."""

from __future__ import annotations

import glob
import os
import sys
import time

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src import gate  # noqa: E402
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402
from src.skin import SkinMatcher  # noqa: E402


def crop_frac(img, frac):
    return img[: max(1, int(round(img.shape[0] * frac)))]


def main():
    refs = []
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png"))):
        name = os.path.basename(path).replace("_ref.png", "").split("_", 1)[1]
        refs.append((name, crop_frac(imread(path), 0.70)))
    matcher = SkinMatcher(refs)

    for name in ("03_maigu_qian.png", "04_xingjie_youxia.png"):
        img = imread(os.path.join(ROOT, "data", "positives", name))
        print("===", name, img.shape[:2])
        for width in (1280, 960, 720):
            h = int(round(img.shape[0] * width / img.shape[1]))
            frame = cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA)
            t0 = time.perf_counter()
            det = detect_grid(frame)
            t1 = time.perf_counter()
            if det is None:
                print(f"  w={width} grid=None")
                continue
            s = det.scale
            ih, iw = frame.shape[:2]
            cards = []
            for x1, y1, x2, y2 in det.boxes:
                x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
                x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
                x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
                cards.append(frame[y1:y2, x1:x2])
            t2 = time.perf_counter()
            ok, score = gate.passes(cards)
            t3 = time.perf_counter()
            t4 = time.perf_counter()
            for card in cards:
                matcher.match_card(crop_frac(card, 0.75), inset=0.02)
            t5 = time.perf_counter()
            print(
                f"  w={width:4d} grid={1000*(t1-t0):5.0f}ms gate={1000*(t3-t2):5.0f}ms "
                f"skin={1000*(t5-t4):5.0f}ms total={1000*(t5-t0):5.0f}ms "
                f"gate_score={score:.1f} ok={ok}"
            )


if __name__ == "__main__":
    main()
