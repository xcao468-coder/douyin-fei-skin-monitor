"""Integration test for LoadingSkinDetector: confirmation + latch + negative."""

from __future__ import annotations

import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.io_utils import imread  # noqa: E402
from src.pipeline import LoadingSkinDetector  # noqa: E402


def main():
    det = LoadingSkinDetector(os.path.join(ROOT, "data", "skins"))
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        img = imread(path)
        det.reset_phase()
        first = det.process(img)
        second = det.process(img)
        third = det.process(img)
        print(
            f"{os.path.basename(path):<28} "
            f"1={None if first is None else first.skin} "
            f"2={None if second is None else (second.skin, second.card_index, second.inliers)} "
            f"3={None if third is None else third.skin}"
        )
        assert first is None and second is not None and third is None

    negs = sorted(
        glob.glob(os.path.join(ROOT, "data", "negatives", "loading_no_fei_*.png"))
    )
    if not negs:
        print("NEG skip: data/negatives/loading_no_fei_*.png not present")
    for path in negs[:2]:
        img = imread(path)
        det.reset_phase()
        a = det.process(img)
        b = det.process(img)
        print(f"NEG {os.path.basename(path):<28} 1={a} 2={b}")
        assert a is None and b is None


if __name__ == "__main__":
    main()
