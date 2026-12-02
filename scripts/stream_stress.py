"""Stress test: JPEG compression and downscale, approximating a live stream."""

from __future__ import annotations

import glob
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src import gate  # noqa: E402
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


def jpeg(img, quality):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("jpeg encode failed")
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def cards_for(img):
    det = detect_grid(img)
    if det is None:
        return None, None
    s = det.scale
    ih, iw = img.shape[:2]
    cards = []
    for x1, y1, x2, y2 in det.boxes:
        x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
        x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
        x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
        cards.append(img[y1:y2, x1:x2])
    return det, cards


def main():
    refs = []
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "skins", "*_ref.png"))):
        name = os.path.basename(path).replace("_ref.png", "").split("_", 1)[1]
        refs.append((name, crop_frac(imread(path), 0.70)))
    work = int(sys.argv[1]) if len(sys.argv) > 1 else 320
    matcher = SkinMatcher(refs, work_height=work)

    for path in sorted(glob.glob(os.path.join(ROOT, "data", "positives", "*.png"))):
        name = os.path.basename(path)
        true_idx, true_skin = TRUE[name]
        base = imread(path)
        print("===", name, base.shape[:2])
        for width in (1280, 960, 720):
            h = int(round(base.shape[0] * width / base.shape[1]))
            resized = cv2.resize(base, (width, h), interpolation=cv2.INTER_AREA)
            for quality in (85, 60, 40, 30):
                img = jpeg(resized, quality)
                det, cards = cards_for(img)
                if det is None:
                    print(f"  w={width:4d} q={quality:2d} grid=None")
                    continue
                ok, score = gate.passes(cards)
                scores = []
                for card in cards:
                    res = matcher.match_card(crop_frac(card, 0.75), inset=0.02)
                    scores.append((res[0].inliers, res[0].name))
                ti, tn = scores[true_idx]
                false_max = max(v for i, (v, _) in enumerate(scores) if i != true_idx)
                passed = ok and ti >= 30 and tn == true_skin and ti >= 3 * false_max
                print(
                    f"  w={width:4d} q={quality:2d} gate={score:6.1f} "
                    f"true={ti:4d} {tn:<14} false_max={false_max:3d} "
                    f"{'OK' if passed else 'FAIL'}"
                )


if __name__ == "__main__":
    main()
