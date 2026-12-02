"""End-to-end OpenCV evaluation: grid -> card crops -> SIFT skin match.

Ground truth used for scoring:
  * the four confirmed positive frames (one known 暃 card each)
  * all other folder labels are NOT treated as ground truth.  The LD-* groups
    are reported only as an indicative stress test.

The negative screens (BP/RS/DG/OOS) test the end-to-end false-alert rate.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections import Counter, defaultdict

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.grid import detect_grid  # noqa: E402
from src import gate  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402
from src.skin import SKIN_LABELS_CN, SkinMatcher  # noqa: E402

CONFIRMED = {
    "01_bipo_feiyin.png": (6, "bipo_feiyin"),
    "02_xiujie_baizai.png": (6, "xiujie_baizai"),
    "03_maigu_qian.png": (1, "maigu_qian"),
    "04_xingjie_youxia.png": (6, "xingjie_youxia"),
}


def crop_frac(img, frac):
    h = img.shape[0]
    return img[: max(1, int(round(h * frac)))]


def main():
    refs = []
    for path in sorted(
        os.path.join(ROOT, "data", "skins", f)
        for f in os.listdir(os.path.join(ROOT, "data", "skins"))
        if f.endswith("_ref.png")
    ):
        base = os.path.basename(path).replace("_ref.png", "")
        name = base.split("_", 1)[1]
        ref_img = imread(path)
        refs.append((name, crop_frac(ref_img, 0.70)))
    matcher = SkinMatcher(refs)

    root = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\17812\Desktop\分类后"
    files = []
    for cat in sorted(os.listdir(root)):
        d = os.path.join(root, cat)
        if not os.path.isdir(d):
            continue
        if not cat.startswith(("LD-", "BP-", "RS-", "DG-", "OOS-")):
            continue
        if cat.startswith("LD-FEAT"):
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

    confirmed_by_hash = {}
    for name, (idx, skin) in CONFIRMED.items():
        p = os.path.join(ROOT, "data", "positives", name)
        confirmed_by_hash[hashlib.sha256(open(p, "rb").read()).hexdigest()] = (idx, skin)

    out_dir = os.path.join(ROOT, "outputs", "skin_eval")
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    t_start = time.time()
    for h, items in by_hash.items():
        cats = sorted({c for c, _ in items})
        cat = cats[0]
        path = items[0][1]
        img = imread(path)
        if img is None:
            continue
        det = detect_grid(img)
        if det is None:
            rows.append(dict(cat=cat, cats=cats, file=path, hash=h, grid=False))
            continue
        s = det.scale
        H, W = img.shape[:2]
        cards = []
        boxes = []
        for x1, y1, x2, y2 in det.boxes:
            x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
            x1 = int(max(0, round(x1)))
            y1 = int(max(0, round(y1)))
            x2 = int(min(W, round(x2)))
            y2 = int(min(H, round(y2)))
            cards.append(img[y1:y2, x1:x2])
            boxes.append((x1, y1, x2, y2))

        gate_ok, gate_score = gate.passes(cards, frame=img)
        if not gate_ok:
            rows.append(
                dict(
                    cat=cat, cats=cats, file=path, hash=h, grid=True,
                    w=W, h=H, gate=False, gate_score=round(gate_score, 1),
                    alert=False, cards=[],
                )
            )
            continue

        card_rows = []
        for i, card in enumerate(cards):
            res = matcher.match_card(crop_frac(card, 0.75), inset=0.02)
            best, second = res[0], res[1]
            card_rows.append(
                dict(
                    idx=i,
                    box=[boxes[i][0], boxes[i][1], boxes[i][2], boxes[i][3]],
                    best=best.name,
                    inliers=int(best.inliers),
                    second=second.name,
                    second_inliers=int(second.inliers),
                )
            )

        best_card = max(card_rows, key=lambda r: r["inliers"])
        second_score = max(
            [r["second_inliers"] for r in card_rows] + [1],
        )
        alert = best_card["inliers"] >= 30 and best_card["inliers"] >= 3.0 * second_score
        rows.append(
            dict(
                cat=cat,
                cats=cats,
                file=path,
                hash=h,
                grid=True,
                w=W,
                h=H,
                gate=True,
                gate_score=round(gate_score, 1),
                best=best_card,
                cards=card_rows,
                alert=alert,
            )
        )
        if alert:
            vis = img.copy()
            x1, y1, x2, y2 = map(int, map(round, best_card["box"]))
            cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 4)
            cv2.putText(
                vis,
                f"{best_card['best']} inl={best_card['inliers']}",
                (max(5, x1 - 100), max(30, y1 - 12)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
                cv2.LINE_AA,
            )
            name = f"ALERT_{cat}_{os.path.basename(path)}.jpg"
            imwrite(os.path.join(out_dir, name), vis)

    print(f"elapsed={time.time() - t_start:.1f}s")
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    # --- confirmed four frames -------------------------------------------------
    print("\n=== confirmed four frames ===")
    for r in rows:
        if r["hash"] not in confirmed_by_hash:
            continue
        true_idx, true_skin = confirmed_by_hash[r["hash"]]
        base = os.path.basename(r["file"])
        bc = r["best"]
        ok = (
            bc["idx"] == true_idx
            and bc["best"] == true_skin
            and bc["inliers"] >= 30
        )
        print(
            f"{base:<28} grid={r['grid']} alert={r.get('alert')} "
            f"best=card{bc['idx']} {bc['best']} inl={bc['inliers']} "
            f"(true card{true_idx} {true_skin}) {'PASS' if ok else 'FAIL'}"
        )
        if r["grid"]:
            for c in r["cards"]:
                print(
                    f"    card {c['idx']:2d} {c['best']:<16} {c['inliers']:4d} "
                    f"| 2nd {c['second']:<16} {c['second_inliers']:4d}"
                )

    # --- per-category summary --------------------------------------------------
    print("\n=== per-category summary (legacy labels are indicative only) ===")
    agg = defaultdict(lambda: dict(n=0, grid=0, alert=0, classes=Counter()))
    for r in rows:
        a = agg[r["cat"]]
        a["n"] += 1
        a["grid"] += int(r["grid"])
        if r.get("alert"):
            a["alert"] += 1
            a["classes"][r["best"]["best"]] += 1
    for cat in sorted(agg):
        a = agg[cat]
        print(
            f"{cat:<52} n={a['n']:3d} grid={a['grid']:3d} alert={a['alert']:3d} "
            f"{dict(a['classes'])}"
        )

    neg = [r for r in rows if r["cat"].startswith(("BP-", "RS-", "DG-", "OOS-"))]
    print(
        f"\nnegative frames: {len(neg)}  false alerts: {sum(bool(r.get('alert')) for r in neg)}"
    )


if __name__ == "__main__":
    main()
