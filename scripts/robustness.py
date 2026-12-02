"""Resolution robustness of grid + skin matching on the four confirmed frames."""

from __future__ import annotations

import glob
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread  # noqa: E402
from src.skin import SkinMatcher  # noqa: E402

TRUE = {
    "01_bipo_feiyin.png": (6, "bipo_feiyin"),
    "02_xiujie_baizai.png": (6, "xiujie_baizai"),
    "03_maigu_qian.png": (1, "maigu_qian"),
    "04_xingjie_youxia.png": (6, "xingjie_youxia"),
}


def crop_frac(img, frac):
    return img[: max(1, int(round(img.shape[0] * frac)))]


def main():
    refs = []
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png"))):
        name = os.path.basename(path).replace("_ref.png", "").split("_", 1)[1]
        refs.append((name, crop_frac(imread(path), 0.70)))
    matcher = SkinMatcher(refs)

    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        name = os.path.basename(path)
        true_idx, true_skin = TRUE[name]
        img0 = imread(path)
        print("===", name, img0.shape[:2])
        for width in (1280, 960, 800, 640, 480):
            h = int(round(img0.shape[0] * width / img0.shape[1]))
            img = cv2.resize(img0, (width, h), interpolation=cv2.INTER_AREA)
            det = detect_grid(img)
            if det is None:
                print(f"  w={width:4d} grid=None")
                continue
            s = det.scale
            ih, iw = img.shape[:2]
            scores = []
            for i, (x1, y1, x2, y2) in enumerate(det.boxes):
                x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
                x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
                x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
                card = crop_frac(img[y1:y2, x1:x2], 0.75)
                res = matcher.match_card(card, inset=0.02)
                scores.append((res[0].inliers, res[0].name))
            true_inl, true_name = scores[true_idx]
            false_max = max(v for i, (v, _) in enumerate(scores) if i != true_idx)
            print(
                f"  w={width:4d} card_ratio={det.debug['card_w']/det.debug['card_h']:.2f} "
                f"true={true_inl:4d} {true_name:<14} false_max={false_max:3d} "
                f"{'OK' if true_inl >= 30 and true_name == true_skin else 'FAIL'}"
            )


if __name__ == "__main__":
    main()
