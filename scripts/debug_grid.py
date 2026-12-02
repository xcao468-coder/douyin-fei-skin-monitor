"""Print grid-fit internals for one or more image paths (Unicode-safe)."""

from __future__ import annotations

import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src import grid as G  # noqa: E402
from src.io_utils import imread  # noqa: E402


def main():
    for p in sys.argv[1:]:
        img = imread(p)
        print("===", os.path.basename(p), None if img is None else img.shape)
        if img is None:
            continue
        im, scale = G._resize_for_detection(img, 1280)
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        v, h = G._edge_maps(gray)
        H, W = gray.shape
        px = v.sum(0).astype(np.float32)
        px = np.convolve(px, np.ones(5, np.float32) / 5, "same")
        L0, pitch, cw, xs, xc = G._fit_x(px)
        print(f" x: L0={L0:.1f} pitch={pitch:.1f} cw={cw:.1f} conf={xc:.2f}")
        x1 = int(max(0, np.floor(L0)))
        x2 = int(min(W, np.ceil(L0 + 4 * pitch + cw)))
        py = h[:, x1:x2].sum(1).astype(np.float32)
        py = np.convolve(py, np.ones(5, np.float32) / 5, "same")
        y0, y1, y2, y3, ys, yc = G._fit_y(py)
        ch = y3 - y2
        gap = y2 - y1
        print(f" y: y0={y0:.1f} y1={y1:.1f} y2={y2:.1f} y3={y3:.1f} conf={yc:.2f}")
        print(
            f" card_h={ch:.1f} gap={gap:.1f} aspect={cw / ch:.3f} gapratio={gap / ch:.3f}"
        )
        print(
            " checks aspect",
            0.40 <= cw / ch <= 0.70,
            "gap",
            0.14 <= gap / ch <= 0.37,
            "conf",
            xc >= 1.8,
            yc >= 1.5,
            "bounds",
            L0 + 4 * pitch + cw <= W + 2,
            y3 <= H + 2,
        )
        print(f" H,W={H},{W} xspan={x1},{x2}")
        det = G.detect_grid(img)
        print(" detect_grid ->", None if det is None else "ok")
        if det is not None:
            print("   boxes", det.boxes, "game", det.game_rect)


if __name__ == "__main__":
    main()
