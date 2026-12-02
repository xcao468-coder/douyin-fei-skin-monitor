"""OpenCV skin matching for the four target 暃 skins.

Each reference image is a clean crop of the skin artwork + skin-name banner.
A loading card is matched against every reference with SIFT + ratio test +
RANSAC homography.  The number of geometric inliers is the class score.

The matcher is deliberately conservative: it only says "this card is skin X"
when one reference wins clearly over the others.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

import cv2
import numpy as np

# order matters for reporting only
SKIN_NAMES = ["bipo_feiyin", "xingjie_youxia", "maigu_qian", "xiujie_baizai"]
SKIN_LABELS_CN = {
    "bipo_feiyin": "碧珀绯影",
    "xingjie_youxia": "星界游侠",
    "maigu_qian": "埋骨钱",
    "xiujie_baizai": "朽木白哉",
}


@dataclass
class Ref:
    name: str
    keypoints: list
    descriptors: np.ndarray
    shape: tuple[int, int]


@dataclass
class MatchResult:
    name: str
    inliers: int
    good: int
    score: float
    homography: Optional[np.ndarray] = None


class SkinMatcher:
    def __init__(
        self,
        refs: Iterable[tuple[str, np.ndarray]],
        ratio: float = 0.72,
        ransac_px: float = 5.0,
        work_height: int = 320,
        nfeatures: int = 2000,
    ):
        self.ratio = ratio
        self.ransac_px = ransac_px
        self.work_height = work_height
        self.sift = cv2.SIFT_create(nfeatures=nfeatures, contrastThreshold=0.015, edgeThreshold=12)
        self.bf = cv2.BFMatcher(cv2.NORM_L2)
        self.refs: list[Ref] = []
        for name, bgr in refs:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            gray = self._resize_height(gray, work_height)
            kp, des = self.sift.detectAndCompute(gray, None)
            if des is None or len(kp) < 10:
                raise ValueError(f"reference {name!r} has too few SIFT features")
            self.refs.append(Ref(name, kp, des, gray.shape))

    @staticmethod
    def _resize_height(gray: np.ndarray, height: int) -> np.ndarray:
        h, w = gray.shape
        if h == 0:
            return gray
        scale = height / float(h)
        return cv2.resize(gray, (max(1, int(round(w * scale))), height), interpolation=cv2.INTER_CUBIC)

    def match_card(self, card_bgr: np.ndarray, inset: float = 0.03) -> list[MatchResult]:
        h, w = card_bgr.shape[:2]
        ix, iy = int(round(w * inset)), int(round(h * inset))
        card = card_bgr[iy : h - iy, ix : w - ix]
        if card.size == 0:
            return [MatchResult(r.name, 0, 0, 0.0) for r in self.refs]
        gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
        gray = self._resize_height(gray, self.work_height)
        kp, des = self.sift.detectAndCompute(gray, None)
        results = []
        if des is None or len(kp) < 10:
            return [MatchResult(r.name, 0, 0, 0.0) for r in self.refs]

        pts_card = np.float32([k.pt for k in kp]).reshape(-1, 2)
        for ref in self.refs:
            matches = self.bf.knnMatch(ref.descriptors, des, k=2)
            good = []
            for pair in matches:
                if len(pair) < 2:
                    continue
                m, n = pair
                if m.distance < self.ratio * n.distance:
                    good.append(m)
            inliers = 0
            H = None
            if len(good) >= 4:
                src = np.float32([ref.keypoints[m.queryIdx].pt for m in good]).reshape(-1, 2)
                dst = np.float32([pts_card[m.trainIdx] for m in good]).reshape(-1, 2)
                H, mask = cv2.findHomography(src, dst, cv2.RANSAC, self.ransac_px, maxIters=2000, confidence=0.995)
                if mask is not None:
                    inliers = int(mask.sum())
            denom = max(1, min(len(ref.keypoints), len(kp)))
            score = inliers / float(denom)
            results.append(MatchResult(ref.name, inliers, len(good), score, H))
        results.sort(key=lambda r: (r.inliers, r.score), reverse=True)
        return results

    def classify(self, card_bgr: np.ndarray, min_inliers: int = 12, min_margin: float = 1.6):
        """Return (winner, results) or (None, results)."""
        results = self.match_card(card_bgr)
        if not results:
            return None, results
        best = results[0]
        second = results[1] if len(results) > 1 else MatchResult("", 0, 0, 0.0)
        if best.inliers < min_inliers:
            return None, results
        if best.inliers < second.inliers * min_margin:
            return None, results
        return best, results
