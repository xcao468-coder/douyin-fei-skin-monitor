"""Check grid detection at lower working resolutions on the confirmed frames."""

from __future__ import annotations

import glob
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402


def main():
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        img = imread(path)
        print("===", os.path.basename(path), img.shape[:2])
        ref = None
        for width in (1280, 1100, 960, 840, 720, 640):
            t = time.time()
            det = detect_grid(img, target_w=width)
            dt = time.time() - t
            if det is None:
                print(f"  w={width:4d}  None  {dt:.2f}s")
                continue
            # boxes in original pixels
            boxes = [
                tuple(round(v / det.scale, 1) for v in b) for b in det.boxes
            ]
            if ref is None:
                ref = boxes
                err = 0.0
            else:
                err = max(
                    abs(a - b)
                    for ba, bb in zip(ref, boxes)
                    for a, b in zip(ba, bb)
                )
            print(
                f"  w={width:4d}  ok  xconf={det.x_conf:5.2f} yconf={det.y_conf:5.2f} "
                f"max_box_err={err:5.1f}  {dt:.2f}s"
            )


if __name__ == "__main__":
    main()
