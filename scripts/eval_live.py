"""Run the loading-skin detector over captured stream frames."""

from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.io_utils import imread  # noqa: E402
from src.pipeline import LoadingSkinDetector  # noqa: E402


def main():
    folder = sys.argv[1]
    det = LoadingSkinDetector(os.path.join(ROOT, "data", "skins"))
    files = sorted(
        os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith((".jpg", ".png"))
    )
    t0 = time.time()
    for path in files:
        img = imread(path)
        t = time.time()
        hit = det.process(img)
        dt = time.time() - t
        last = det.last
        if last.get("grid") or hit is not None:
            print(
                f"{os.path.basename(path):<20} {dt:4.2f}s grid={last.get('grid')} "
                f"gate={last.get('gate')} score={last.get('gate_score'):.1f} "
                f"best={last.get('best')} inl={last.get('inliers')} "
                f"second={last.get('second')} inl2={last.get('second_inliers')} "
                f"HIT={None if hit is None else hit.skin}"
            )
    print(f"frames={len(files)} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
