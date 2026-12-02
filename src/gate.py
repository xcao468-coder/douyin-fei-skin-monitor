"""Cheap frame-level gate: does this grid really look like loading cards?

Loading cards have a strong, continuous golden/blue frame on both sides.
Spurious 5x2 grids found on BP/result screens (UI panels, splash-art slices)
do not.  The median Sobel-x response in the left/right 5% strips of the ten
cards separates the two groups cleanly on the collected screenshots.

This is intentionally only a gate; the SIFT skin matcher does the fine-grained
decision afterwards.
"""

from __future__ import annotations

import numpy as np
import cv2


def border_score(card_bgr: np.ndarray) -> float:
    h, w = card_bgr.shape[:2]
    if h < 32 or w < 16:
        return 0.0
    gray = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2GRAY)
    sx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    bw = max(2, int(round(w * 0.05)))
    return float((sx[:, :bw].mean() + sx[:, -bw:].mean()) * 0.5)


def frame_border_score(cards: list[np.ndarray]) -> float:
    scores = [border_score(c) for c in cards if c is not None and c.size]
    if not scores:
        return 0.0
    return float(np.median(scores))


def green_fraction(
    frame_bgr: np.ndarray,
    top: float = 0.10,
    bottom: float = 0.10,
    left: float = 0.03,
    right: float = 0.03,
) -> float:
    """Fraction of the central frame that is clearly green.

    The top/bottom margins skip streamer banners, subtitles and facecams so a
    green overlay cannot make a real loading screen look like gameplay.
    """
    h, w = frame_bgr.shape[:2]
    y1, y2 = int(h * top), int(h * (1.0 - bottom))
    x1, x2 = int(w * left), int(w * (1.0 - right))
    roi = frame_bgr[y1:y2, x1:x2]
    if roi.size == 0:
        roi = frame_bgr
    small = cv2.resize(roi, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
    b, g, r = small[:, :, 0], small[:, :, 1], small[:, :, 2]
    return float(((g > b + 12) & (g > r + 12)).mean())


# Calibrated on 56 loading screens and 63 BP/RS/DG grids.  The worst
# *non-暃* loading frame scores 51.5, but all 30 暃-positive loading frames
# score 78-130 and live 暃 hits score 91-180.  The pick/lineup screen (large
# splash art + ten portraits) can score 52-57 and produced false SIFT hits,
# so the gate is raised to 70: it keeps every observed 暃-positive frame while
# rejecting the pick phase.
BORDER_GATE = 70.0

# Loading screens are blue/purple; gameplay is dominated by the green map.
# Central-region dataset: loading max 0.030, BP max 0.064, RS max 0.034;
# live game frames are typically 0.3-0.6.  This only avoids running SIFT on
# obvious gameplay.
MAX_GREEN = 0.08


def passes(
    cards: list[np.ndarray],
    threshold: float = BORDER_GATE,
    frame: np.ndarray | None = None,
    max_green: float = MAX_GREEN,
) -> tuple[bool, float]:
    score = frame_border_score(cards)
    if frame is not None and green_fraction(frame) > max_green:
        return False, score
    return score >= threshold, score

