"""Run the SIFT skin matcher on the four confirmed loading screens.

Prints per-card scores and writes a labelled contact sheet for visual review.
"""

from __future__ import annotations

import glob
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402
from src.skin import SKIN_LABELS_CN, SkinMatcher  # noqa: E402


def main():
    refs = []
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png"))):
        name = os.path.basename(path).replace("_ref.png", "")
        name = name.split("_", 1)[1] if name[:2].isdigit() else name
        refs.append((name, imread(path)))
    matcher = SkinMatcher(refs)

    out_dir = os.path.join(ROOT, "outputs", "skin_debug")
    os.makedirs(out_dir, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        img = imread(path)
        det = detect_grid(img)
        print("===", os.path.basename(path))
        if det is None:
            print("  grid not found")
            continue
        boxes = det.boxes if det.scale == 1.0 else [
            (x1 / det.scale, y1 / det.scale, x2 / det.scale, y2 / det.scale)
            for x1, y1, x2, y2 in det.boxes
        ]
        tiles = []
        for i, (x1, y1, x2, y2) in enumerate(boxes):
            H, W = img.shape[:2]
            x1 = int(max(0, round(x1)))
            y1 = int(max(0, round(y1)))
            x2 = int(min(W, round(x2)))
            y2 = int(min(H, round(y2)))
            card = img[y1:y2, x1:x2]
            results = matcher.match_card(card)
            best = results[0]
            second = results[1]
            print(
                f"  card {i:2d} {best.name:<16} inl={best.inliers:3d} good={best.good:3d} "
                f"| 2nd {second.name:<16} inl={second.inliers:3d}"
            )
            tile = cv2.resize(card, (180, 320), interpolation=cv2.INTER_AREA)
            cv2.rectangle(tile, (0, 0), (179, 319), (0, 255, 0), 2)
            cv2.putText(
                tile,
                f"{i}:{best.name[:10]} {best.inliers}",
                (4, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                1,
                cv2.LINE_AA,
            )
            cv2.putText(
                tile,
                f"2nd:{second.name[:8]} {second.inliers}",
                (4, 44),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 255, 255),
                1,
                cv2.LINE_AA,
            )
            tiles.append(tile)
        sheet = np.vstack([np.hstack(tiles[:5]), np.hstack(tiles[5:])])
        out = os.path.join(out_dir, os.path.basename(path).replace(".png", "_skin.jpg"))
        imwrite(out, sheet)
        print("  saved", out)


if __name__ == "__main__":
    main()
