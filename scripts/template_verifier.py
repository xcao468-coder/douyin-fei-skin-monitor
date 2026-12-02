"""Mean-template loading-card verifier (pure OpenCV/numpy, no ML module).

Each card is resized to 64x128, standardized, and correlated with the mean
loading-card template and the mean non-loading template.  Evaluated with
leave-category-out splits on the hard false-alert screens.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import defaultdict

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.io_utils import imread  # noqa: E402

W, H = 64, 128


def card_vec(img, box):
    x1, y1, x2, y2 = map(int, map(round, box))
    ih, iw = img.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(iw, x2), min(ih, y2)
    if x2 - x1 < 8 or y2 - y1 < 16:
        return None
    card = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    card = cv2.resize(card, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32)
    card = (card - card.mean()) / (card.std() + 1e-6)
    return card.ravel()


def frame_vecs(frames):
    out = []
    for f in frames:
        img = imread(f["file"])
        if img is None:
            continue
        vecs = [card_vec(img, c["box"]) for c in f["cards"]]
        out.append(dict(cat=f["cat"], file=f["file"], vecs=vecs))
    return out


def train_templates(vecs, labels):
    pos = [v for v, y in zip(vecs, labels) if y == 1 and v is not None]
    neg = [v for v, y in zip(vecs, labels) if y == -1 and v is not None]
    return np.mean(pos, axis=0), np.mean(neg, axis=0)


def classify(v, pos_mean, neg_mean):
    if v is None:
        return False, 0.0, 0.0
    ps = float(np.dot(v, pos_mean) / len(v))
    ns = float(np.dot(v, neg_mean) / len(v))
    return ps > ns, ps, ns


def main():
    frames = json.load(open(os.path.join(ROOT, "outputs", "skin_eval", "results.json"), encoding="utf-8"))
    frames = [f for f in frames if f.get("grid")]
    frames = frame_vecs(frames)
    print("frames:", len(frames))

    holdouts = [
        "BP-POS-01_暃最终锁定（正样本）",
        "RS-03_赛后数据面板",
        "BP-BAN-01_禁用英雄阶段",
        "BP-NEG-03_非暃热门打野锁定（负）",
    ]
    for hold in holdouts:
        train_v, train_y, test = [], [], []
        for f in frames:
            if f["cat"] == hold:
                test.append(f)
                continue
            y = 1 if f["cat"].startswith("LD-") else -1
            for v in f["vecs"]:
                if v is not None:
                    train_v.append(v)
                    train_y.append(y)
        pm, nm = train_templates(train_v, train_y)
        accepted, total_frames = 0, 0
        per_frame = []
        for f in test:
            ok = sum(classify(v, pm, nm)[0] for v in f["vecs"] if v is not None)
            per_frame.append((ok, f["file"]))
            accepted += int(ok >= 8)
            total_frames += 1
        print(f"\nholdout {hold}: frames={total_frames} frame_accept(>=8/10)={accepted}")
        for ok, path in per_frame[:6]:
            print(f"   {ok:2d}/10 {os.path.basename(path)}")

    # Random frame-level split (no leakage within a frame).
    rng = np.random.default_rng(0)
    idx = rng.permutation(len(frames))
    split = len(frames) * 4 // 5
    train_f = [frames[i] for i in idx[:split]]
    test_f = [frames[i] for i in idx[split:]]
    tv, ty = [], []
    for f in train_f:
        y = 1 if f["cat"].startswith("LD-") else -1
        for v in f["vecs"]:
            if v is not None:
                tv.append(v)
                ty.append(y)
    pm, nm = train_templates(tv, ty)
    correct_frames = 0
    for f in test_f:
        ok = sum(classify(v, pm, nm)[0] for v in f["vecs"] if v is not None)
        is_loading = f["cat"].startswith("LD-")
        pred = ok >= 8
        correct_frames += int(pred == is_loading)
        if pred != is_loading:
            print(f"  wrong: {ok}/10 pred={pred} true={is_loading} {os.path.basename(f['file'])}")
    print(f"\nrandom split: {correct_frames}/{len(test_f)} frames correct")


if __name__ == "__main__":
    main()
