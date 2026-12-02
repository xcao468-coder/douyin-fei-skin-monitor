r"""Evaluate the OpenCV card-grid detector on the supplied screenshot folders.

Usage (PowerShell, path with Chinese characters passed as argv):
    .\.venv\Scripts\python.exe scripts\eval_grid.py "C:\Users\...\分类后"

Only the category folders relevant to the loading screen are read:
  positives (grid expected):   LD-*
  negatives (grid absent):     BP-*, RS-*, DG-*, OOS-*
Duplicates are removed by SHA-256.  The legacy positive/negative *skin* labels
are deliberately NOT used here.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections import Counter, defaultdict

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.grid import detect_grid, scale_boxes  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402


def category_dirs(root: str):
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isdir(path):
            yield name, path


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: eval_grid.py <dataset-root>")
    root = sys.argv[1]
    if not os.path.isdir(root):
        raise SystemExit(f"not a directory: {root!r}")

    files = []
    for cat, d in category_dirs(root):
        if not (cat.startswith(("LD-", "BP-", "RS-", "DG-", "OOS-"))):
            continue
        for name in sorted(os.listdir(d)):
            if name.lower().endswith((".png", ".jpg", ".jpeg")):
                files.append((cat, os.path.join(d, name)))

    by_hash = {}
    for cat, path in files:
        try:
            h = hashlib.sha256(open(path, "rb").read()).hexdigest()
        except OSError:
            continue
        by_hash.setdefault(h, []).append((cat, path))

    print(f"files={len(files)} unique={len(by_hash)}")
    dups = {h: v for h, v in by_hash.items() if len(v) > 1}
    if dups:
        print(f"duplicate groups={len(dups)}")
        for h, items in list(dups.items())[:12]:
            print("  dup:", [(c, os.path.basename(p)) for c, p in items])

    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs", "grid_eval")
    os.makedirs(out_dir, exist_ok=True)

    rows = []
    t_start = time.time()
    for h, items in by_hash.items():
        cats = sorted({c for c, _ in items})
        cat = cats[0]
        path = items[0][1]
        # skip cropped feature material, not a full loading screen
        if cat.startswith("LD-FEAT"):
            continue
        img = imread(path)
        if img is None:
            continue
        t0 = time.time()
        det = detect_grid(img)
        dt = time.time() - t0
        positive = cat.startswith("LD-")
        row = {
            "hash": h,
            "cats": cats,
            "file": path,
            "w": img.shape[1],
            "h": img.shape[0],
            "positive": positive,
            "detected": det is not None,
            "xconf": None if det is None else round(float(det.x_conf), 2),
            "yconf": None if det is None else round(float(det.y_conf), 2),
            "card_ratio": None
            if det is None
            else round(float(det.debug["card_w"] / det.debug["card_h"]), 3),
            "gap_ratio": None
            if det is None
            else round(float(det.debug["gap"] / det.debug["card_h"]), 3),
            "dt": round(dt, 3),
        }
        rows.append(row)

        # save every miss / false positive for visual review
        if det is not None and not positive:
            vis = img.copy()
            for i, (x1, y1, x2, y2) in enumerate(scale_boxes(det, 1.0 / det.scale)):
                x1, y1, x2, y2 = map(int, map(round, (x1, y1, x2, y2)))
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 255, 0), 2)
            name = f"FP_{cat}_{os.path.basename(path)}.jpg"
            imwrite(os.path.join(out_dir, name), vis)
        elif det is None and positive:
            name = f"MISS_{cat}_{os.path.basename(path)}.jpg"
            imwrite(os.path.join(out_dir, name), img)

    pos = [r for r in rows if r["positive"]]
    neg = [r for r in rows if not r["positive"]]
    tp = sum(r["detected"] for r in pos)
    fp = sum(r["detected"] for r in neg)
    print(f"evaluated={len(rows)} elapsed={time.time() - t_start:.2f}s")
    print(f"positives={len(pos)} recall={tp}/{len(pos)} = {100.0 * tp / max(1, len(pos)):.1f}%")
    print(f"negatives={len(neg)} false-pos={fp}/{len(neg)} = {100.0 * fp / max(1, len(neg)):.1f}%")
    print("misses by category:", dict(Counter(r["cats"][0] for r in pos if not r["detected"])))
    print("false positives:")
    for r in neg:
        if r["detected"]:
            print(
                f"  {r['cats'][0]:<52} {r['w']}x{r['h']} "
                f"xconf={r['xconf']} yconf={r['yconf']} "
                f"card_ratio={r['card_ratio']} gap_ratio={r['gap_ratio']}"
            )
    print("missed positives:")
    for r in pos:
        if not r["detected"]:
            print(f"  {r['cats'][0]:<52} {r['w']}x{r['h']} {os.path.basename(r['file'])}")

    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
