"""Geometry distributions of grid candidates on screenshots + live frames."""

from __future__ import annotations

import hashlib
import os
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402


def geom(img):
    det = detect_grid(img)
    if det is None:
        return None
    H, W = img.shape[:2]
    boxes = det.boxes
    x1 = min(b[0] for b in boxes) / det.scale
    x2 = max(b[2] for b in boxes) / det.scale
    y1 = min(b[1] for b in boxes) / det.scale
    y2 = max(b[3] for b in boxes) / det.scale
    return dict(
        cx=(x1 + x2) / 2 / W,
        width=(x2 - x1) / W,
        top=y1 / H,
        bottom=y2 / H,
        aspect=det.debug["card_w"] / det.debug["card_h"],
    )


def main():
    root = r"C:\Users\17812\Desktop\分类后"
    seen = set()
    groups = defaultdict(list)
    for cat in sorted(os.listdir(root)):
        d = os.path.join(root, cat)
        if not os.path.isdir(d) or not cat.startswith(("LD-", "BP-", "RS-", "DG-", "OOS-")):
            continue
        for f in sorted(os.listdir(d)):
            if not f.lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            p = os.path.join(d, f)
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            img = imread(p)
            g = geom(img)
            if g:
                groups[cat.split("_")[0]].append(g)

    live_dir = os.path.join(ROOT, "outputs", "live_capture")
    for f in sorted(os.listdir(live_dir)):
        img = imread(os.path.join(live_dir, f))
        g = geom(img)
        if g:
            groups["LIVE"].append(g)

    print(f"{'group':<10} {'n':>3} | cx min/med/max | width min/med/max | top min | aspect med")
    for cat, vals in sorted(groups.items()):
        a = np.array([[v["cx"], v["width"], v["top"], v["aspect"]] for v in vals])
        def s(i):
            v = a[:, i]
            return f"{v.min():.2f}/{np.median(v):.2f}/{v.max():.2f}"
        print(
            f"{cat:<10} {len(vals):>3} | {s(0)} | {s(1)} | {a[:,2].min():.2f} | {np.median(a[:,3]):.2f}"
        )

    for width_min in (0.52, 0.55, 0.58, 0.60):
        print(f"\nwidth>={width_min:.2f} pass rates:")
        for cat, vals in sorted(groups.items()):
            ok = sum(v["width"] >= width_min for v in vals)
            print(f"  {cat:<10} {ok:3d}/{len(vals):3d}")


if __name__ == "__main__":
    main()
