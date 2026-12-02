"""Dump simple per-card layout features from cached grid detections.

Used to decide whether a cheap loading-card verifier can reject BP/result
screens before the skin matcher runs.
"""

from __future__ import annotations

import json
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.io_utils import imread  # noqa: E402


def features(card):
    h, w = card.shape[:2]
    if h < 40 or w < 20:
        return None
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(card, cv2.COLOR_BGR2HSV)
    edges = cv2.Canny(gray, 60, 160)
    bottom = gray[int(h * 0.72) :]
    middle = gray[int(h * 0.25) : int(h * 0.65)]
    top = gray[: int(h * 0.65)]

    # horizontal divider: strongest row-mean of horizontal gradient in 55..85%
    sobel_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    band = sobel_y[int(h * 0.55) : int(h * 0.85)]
    row_grad = band.mean(axis=1)
    divider = float(row_grad.max() / (row_grad.mean() + 1e-6))

    # vertical border strength: mean gradient on the left/right 4% strips
    sx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    bw = max(2, int(w * 0.05))
    border = float((sx[:, :bw].mean() + sx[:, -bw:].mean()) / 2.0)

    return dict(
        aspect=h / float(w),
        bottom_dark=float(bottom.mean() / (middle.mean() + 1e-6)),
        bottom_edge=float(edges[int(h * 0.72) :].mean() / 255.0),
        mid_edge=float(edges[int(h * 0.25) : int(h * 0.65)].mean() / 255.0),
        divider=divider,
        border=border,
        sat=float(hsv[:, :, 1].mean() / 255.0),
        val=float(hsv[:, :, 2].mean() / 255.0),
        texture=float(cv2.Laplacian(top, cv2.CV_32F).var()),
    )


def main():
    results_path = os.path.join(ROOT, "outputs", "skin_eval", "results.json")
    results = json.load(open(results_path, encoding="utf-8"))
    rows = []
    for r in results:
        if not r.get("grid"):
            continue
        img = imread(r["file"])
        if img is None:
            continue
        for c in r["cards"]:
            x1, y1, x2, y2 = map(int, map(round, c["box"]))
            H, W = img.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(W, x2), min(H, y2)
            f = features(img[y1:y2, x1:x2])
            if f is None:
                continue
            f.update(
                cat=r["cat"],
                file=os.path.basename(r["file"]),
                idx=c["idx"],
                inl=c["inliers"],
            )
            rows.append(f)

    import csv

    out = os.path.join(ROOT, "outputs", "skin_eval", "card_features.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("wrote", out, len(rows), "cards")

    groups = {}
    for r in rows:
        key = r["cat"].split("_")[0]
        groups.setdefault(key, []).append(r)
    keys = ["aspect", "bottom_dark", "bottom_edge", "divider", "border", "sat", "val", "texture"]
    print(f"{'group':<10} {'n':>5} | " + " | ".join(f"{k:>11}" for k in keys))
    for key, rs in sorted(groups.items()):
        vals = []
        for k in keys:
            arr = np.array([r[k] for r in rs], dtype=np.float32)
            vals.append(f"{np.median(arr):11.2f}")
        print(f"{key:<10} {len(rs):5d} | " + " | ".join(vals))
    print("\n(median per group)")


if __name__ == "__main__":
    main()
