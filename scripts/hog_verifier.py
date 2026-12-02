"""Quick HOG+SVM loading-card verifier experiment.

Positive cards come from the LD-* loading screens, negative cards from the
spurious grids found on BP/RS screens.  The goal is to see whether a cheap
classic classifier can reject the BP splash-art boxes that currently cause
end-to-end false alerts.
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.io_utils import imread  # noqa: E402

CARD_W, CARD_H = 64, 128
HOG = cv2.HOGDescriptor(
    (CARD_W, CARD_H), (16, 16), (8, 8), (8, 8), 9
)


def card_desc(img, box):
    x1, y1, x2, y2 = map(int, map(round, box))
    H, W = img.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(W, x2), min(H, y2)
    if x2 - x1 < 8 or y2 - y1 < 16:
        return None
    card = img[y1:y2, x1:x2]
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (CARD_W, CARD_H), interpolation=cv2.INTER_AREA)
    return HOG.compute(gray).ravel()


def load_dataset():
    results = json.load(open(os.path.join(ROOT, "outputs", "skin_eval", "results.json"), encoding="utf-8"))
    frames = []
    for r in results:
        if not r.get("grid"):
            continue
        img = imread(r["file"])
        if img is None:
            continue
        descs = []
        for c in r["cards"]:
            d = card_desc(img, c["box"])
            descs.append(d)
        frames.append(dict(cat=r["cat"], file=r["file"], descs=descs))
    return frames


def train_svm(X, y):
    svm = cv2.ml.SVM_create()
    svm.setType(cv2.ml.SVM_C_SVC)
    svm.setKernel(cv2.ml.SVM_LINEAR)
    svm.setC(1.0)
    svm.setTermCriteria((cv2.TERM_CRITERIA_COUNT, 2000, 1e-3))
    svm.train(np.asarray(X, np.float32), cv2.ml.ROW_SAMPLE, np.asarray(y, np.int32))
    return svm


def frame_accept(svm, descs, need=8):
    ok = 0
    for d in descs:
        if d is None:
            continue
        pred = svm.predict(d.reshape(1, -1))[1][0][0]
        ok += int(pred > 0)
    return ok, ok >= need


def main():
    frames = load_dataset()
    print("frames with grids:", len(frames))
    by_cat = defaultdict(list)
    for f in frames:
        by_cat[f["cat"]].append(f)
    for cat, fs in sorted(by_cat.items()):
        print(f"  {cat:<52} frames={len(fs)}")

    # Leave-one-category-out on the hard cases, and a random frame split.
    holdouts = [
        "BP-POS-01_暃最终锁定（正样本）",
        "RS-03_赛后数据面板",
        "BP-BAN-01_禁用英雄阶段",
    ]
    for hold in holdouts:
        X, y, test = [], [], []
        for f in frames:
            if f["cat"] == hold:
                test.extend([d for d in f["descs"] if d is not None])
                continue
            label = 1 if f["cat"].startswith("LD-") else -1
            for d in f["descs"]:
                if d is not None:
                    X.append(d)
                    y.append(label)
        svm = train_svm(X, y)
        pred = svm.predict(np.asarray(test, np.float32))[1].ravel()
        acc = float((pred > 0).mean())
        print(f"holdout {hold:<50} cards={len(test):4d} loading-accept={acc:.3f}")

    # Confirm the four true cards are accepted when their frames are excluded.
    confirmed_hashes = set()
    import hashlib

    for name in ("01_bipo_feiyin.png", "02_xiujie_baizai.png", "03_maigu_qian.png", "04_xingjie_youxia.png"):
        p = os.path.join(ROOT, "data", "positives", name)
        confirmed_hashes.add(hashlib.sha256(open(p, "rb").read()).hexdigest())

    X, y = [], []
    for f in frames:
        if f["cat"].startswith("LD-"):
            continue
        label = -1
        for d in f["descs"]:
            if d is not None:
                X.append(d)
                y.append(label)
    # add all loading frames except the four confirmed
    for f in frames:
        if not f["cat"].startswith("LD-"):
            continue
        h = hashlib.sha256(open(f["file"], "rb").read()).hexdigest()
        if h in confirmed_hashes:
            continue
        for d in f["descs"]:
            if d is not None:
                X.append(d)
                y.append(1)
    svm = train_svm(X, y)
    print("\nheld-out confirmed frames:")
    for f in frames:
        h = hashlib.sha256(open(f["file"], "rb").read()).hexdigest()
        if h in confirmed_hashes:
            ok, accept = frame_accept(svm, f["descs"])
            print(f"  {os.path.basename(f['file']):<50} cards_accept={ok}/10 frame={accept}")


if __name__ == "__main__":
    main()
