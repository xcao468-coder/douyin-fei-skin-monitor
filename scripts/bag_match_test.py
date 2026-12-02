"""Feasibility test: match the in-game gold-bag HUD icon across frames."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.io_utils import imread, imwrite  # noqa: E402

FOLDER = Path.home() / "Desktop" / "\u5224\u65ad"
TEMPLATE_SRC = FOLDER / "b1c7c32488635feca4c3c9ee22afc55a.jpg"
W = 1280
# Bag in the original 2844x1280 frame: x 175-260, y 445-540.
BOX = (175, 445, 260, 540)


def prep(img):
    h, w = img.shape[:2]
    return cv2.resize(img, (W, int(round(h * W / w))), interpolation=cv2.INTER_AREA)


def main():
    src = prep(imread(str(TEMPLATE_SRC)))
    s = W / 2844.0
    x1, y1, x2, y2 = [int(round(v * s)) for v in BOX]
    template = src[y1:y2, x1:x2]
    print("template", template.shape, "at", (x1, y1, x2, y2))
    imwrite(str(ROOT / "outputs" / "judge_15" / "bag_template.png"), template, 95)

    files = sorted(
        p for p in FOLDER.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")
    )
    for path in files:
        img = prep(imread(str(path)))
        h, w = img.shape[:2]
        # Broad left-side HUD ROI.
        roi = img[int(h * 0.22): int(h * 0.62), 0: int(w * 0.26)]
        if roi.shape[0] < template.shape[0] or roi.shape[1] < template.shape[1]:
            print(path.name, "ROI too small")
            continue
        res = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, maxloc = cv2.minMaxLoc(res)
        # Also try edge templates to reduce background/color effects.
        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        gray_t = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
        edge_roi = cv2.Canny(gray_roi, 60, 160)
        edge_t = cv2.Canny(gray_t, 60, 160)
        res_e = cv2.matchTemplate(edge_roi, edge_t, cv2.TM_CCOEFF_NORMED)
        _, maxe, _, maxel = cv2.minMaxLoc(res_e)
        print(
            f"{path.name[:22]:<22} color={maxv:.3f} @{maxloc} edge={maxe:.3f} @{maxel}",
            flush=True,
        )


if __name__ == "__main__":
    main()
