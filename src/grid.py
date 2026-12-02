"""OpenCV-only detection of the Honor of Kings 5x2 loading-card grid.

The loading screen always shows ten tall hero cards: five columns, two rows,
with a large VS badge between the rows.  We anchor on the card frame edges
(not on the whole 16:9 game picture), because streamers crop/scale/overlay the
game window differently.

The detector uses two 1-D "comb" fits:
  x: five card widths + four inter-card gaps (10 vertical border lines)
  y: two card rows with a fixed inter-row gap (4 horizontal border lines)

It returns the ten card boxes plus a fitted 16:9 game rectangle.  The game
rectangle is derived from the *bottom row* only, so a clipped top row or a
streamer banner over the top row does not hurt the fit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

# Normalised geometry of the loading-card grid inside the 16:9 game picture.
# Measured on a clean 1280x720 frame (data/positives/04_xingjie_youxia.png).
# x: left edge of first card / right edge of last card
# y: top and bottom of the *bottom* card row
LAYOUT = {
    "grid_left": 202.0 / 1280.0,
    "grid_right": 1078.0 / 1280.0,
    "row2_top": 359.0 / 720.0,
    "row2_bottom": 648.0 / 720.0,
    "aspect": 16.0 / 9.0,
}

# Candidate search ranges, normalised by frame width/height.
X_PITCH_RANGE = (0.115, 0.152)
X_WIDTH_RANGE = (0.080, 0.133)
Y_HEIGHT_RANGE = (0.335, 0.445)
Y_GAP_RANGE = (0.065, 0.135)


@dataclass
class GridDetection:
    boxes: list[tuple[float, float, float, float]]  # 10 boxes, row-major
    x_edges: np.ndarray  # 10 values: L0,R0,L1,R1,...,L4,R4
    y_edges: tuple[float, float, float, float]  # top_top, top_bottom, bot_top, bot_bottom
    game_rect: tuple[float, float, float, float]  # x, y, w, h in original pixels
    score: float = 0.0
    x_conf: float = 0.0
    y_conf: float = 0.0
    scale: float = 1.0
    debug: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.boxes) == 10


def _resize_for_detection(bgr: np.ndarray, target_w: int = 1280):
    h, w = bgr.shape[:2]
    scale = target_w / float(w)
    out = cv2.resize(
        bgr, (target_w, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA
    )
    return out, scale


def _edge_maps(gray: np.ndarray):
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(gray, 50, 150)
    h, w = gray.shape
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(9, int(h * 0.035))))
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, int(w * 0.020)), 1))
    vertical = cv2.morphologyEx(edges, cv2.MORPH_OPEN, vk)
    horizontal = cv2.morphologyEx(edges, cv2.MORPH_OPEN, hk)
    return vertical, horizontal


def _fit_x(px: np.ndarray):
    """Return (L0, pitch, card_w, score, confidence)."""
    w_frame = len(px)
    px = px.astype(np.float32)
    best = (-1.0, 0.0, 0.0, 0.0)

    ks = np.arange(5, dtype=np.float32)

    def eval_candidates(L0s, pitch, card_w, jitter=0):
        idx_l = L0s[:, None] + ks[None, :] * pitch
        idx_l = np.clip(np.round(idx_l).astype(np.int32), 0, w_frame - 1)
        idx_r = np.clip(np.round(idx_l + card_w).astype(np.int32), 0, w_frame - 1)
        if jitter:
            sl = np.maximum.reduce(
                [
                    px[np.clip(idx_l + d, 0, w_frame - 1)]
                    for d in range(-jitter, jitter + 1)
                ]
            )
            sr = np.maximum.reduce(
                [
                    px[np.clip(idx_r + d, 0, w_frame - 1)]
                    for d in range(-jitter, jitter + 1)
                ]
            )
        else:
            sl, sr = px[idx_l], px[idx_r]
        return sl.sum(axis=1) + sr.sum(axis=1)

    def valid(L0, pitch, card_w):
        return (
            L0 >= 0
            and pitch > 0
            and card_w > 0
            and card_w < pitch
            and L0 + 4 * pitch + card_w <= w_frame + 0.5
        )

    # coarse grid search (4 px L0 step, no jitter)
    p_lo, p_hi = X_PITCH_RANGE
    w_lo, w_hi = X_WIDTH_RANGE
    for pitch in np.arange(p_lo, p_hi, 0.003) * w_frame:
        for card_w in np.arange(w_lo, min(w_hi, pitch / w_frame - 0.004), 0.003) * w_frame:
            max_l0 = w_frame - 4.0 * pitch - card_w
            if max_l0 <= 2:
                continue
            L0s = np.arange(0.0, max_l0, 4.0, dtype=np.float32)
            scores = eval_candidates(L0s, pitch, card_w)
            i = int(np.argmax(scores))
            if scores[i] > best[0]:
                best = (float(scores[i]), float(L0s[i]), float(pitch), float(card_w))

    # coordinate refine; the smoothed projection tolerates +/-1 px jitter
    if best[0] > 0:
        _, L0, pitch, card_w = best
        for span, step in ((4.0, 1.0), (0.004 * w_frame, 0.001 * w_frame)):
            # L0
            for d in np.arange(-span, span + 0.01, step):
                cand = (L0 + d, pitch, card_w)
                if not valid(*cand):
                    continue
                s = float(eval_candidates(np.array([cand[0]], np.float32), cand[1], cand[2], 1)[0])
                if s > best[0]:
                    best = (s, *cand)
                    _, L0, pitch, card_w = best
            # pitch
            for d in np.arange(-span, span + 0.01, step):
                cand = (L0, pitch + d, card_w)
                if not valid(*cand):
                    continue
                s = float(eval_candidates(np.array([cand[0]], np.float32), cand[1], cand[2], 1)[0])
                if s > best[0]:
                    best = (s, *cand)
                    _, L0, pitch, card_w = best
            # card width
            for d in np.arange(-span, span + 0.01, step):
                cand = (L0, pitch, card_w + d)
                if not valid(*cand):
                    continue
                s = float(eval_candidates(np.array([cand[0]], np.float32), cand[1], cand[2], 1)[0])
                if s > best[0]:
                    best = (s, *cand)
                    _, L0, pitch, card_w = best

    score, L0, pitch, card_w = best
    span0 = int(max(0, np.floor(L0)))
    span1 = int(min(w_frame, np.ceil(L0 + 4 * pitch + card_w)))
    baseline = float(np.mean(px[span0:span1])) + 1e-6
    peak_mean = score / 10.0
    conf = peak_mean / baseline
    return L0, pitch, card_w, score, conf


def _fit_y(py: np.ndarray):
    """Return (y_top_top, y_top_bottom, y_bot_top, y_bot_bottom, score, conf)."""
    h_frame = len(py)
    py = py.astype(np.float32)
    y3s = np.arange(0.855, 0.956, 0.0015, dtype=np.float32) * h_frame

    def gather(vals):
        idx = np.clip(np.round(vals).astype(np.int32), 0, h_frame - 1)
        return np.maximum.reduce(
            [py[np.clip(idx + d, 0, h_frame - 1)] for d in (-1, 0, 1)]
        )

    card_hs = (
        np.arange(*Y_HEIGHT_RANGE, 0.0015, dtype=np.float32) * h_frame
    )[:, None, None]
    gaps = (np.arange(*Y_GAP_RANGE, 0.0015, dtype=np.float32) * h_frame)[
        None, :, None
    ]
    y3 = y3s[None, None, :]
    y2 = y3 - card_hs
    y1 = y2 - gaps
    y0 = y1 - card_hs

    valid = (
        (y2 > 0)
        & (y1 > 0)
        & (y0 >= -0.06 * h_frame)
        & (y0 <= 0.16 * h_frame)
    )
    if not valid.any():
        raise ValueError("invalid y search ranges")

    scores = gather(y3) + gather(y2) + 0.75 * gather(y1)
    y0_ok = y0 >= 0
    scores = scores + np.where(y0_ok, 0.45 * gather(np.where(y0_ok, y0, 0.0)), 0.0)
    scores = np.where(valid, scores, -1.0)

    flat = int(np.argmax(scores))
    i_h, i_g, i_y = np.unravel_index(flat, scores.shape)
    score = float(scores[i_h, i_g, i_y])
    y0 = float(y0[i_h, i_g, i_y])
    y1 = float(y1[i_h, i_g, i_y])
    card_h = float(card_hs[i_h, 0, 0])
    gap = float(gaps[0, i_g, 0])
    y2 = y1 + gap
    y3 = y2 + card_h

    lo = int(max(0, min(y3 - 2 * card_h - gap, y1)))
    hi = int(min(h_frame, y3))
    baseline = float(np.mean(py[lo:hi])) + 1e-6
    conf = (score / 3.75) / baseline
    return y0, y1, y2, y3, score, conf


def detect_grid(bgr: np.ndarray, target_w: int = 1280) -> Optional[GridDetection]:
    """Detect the 5x2 loading-card grid.  Returns None when geometry is invalid."""
    img, scale = _resize_for_detection(bgr, target_w)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    vertical, horizontal = _edge_maps(gray)
    H, W = gray.shape

    px = vertical.sum(axis=0).astype(np.float32)
    px = np.convolve(px, np.ones(5, np.float32) / 5, mode="same")
    L0, pitch, card_w, x_score, x_conf = _fit_x(px)

    # horizontal projection restricted to the card columns
    x1 = int(max(0, np.floor(L0)))
    x2 = int(min(W, np.ceil(L0 + 4 * pitch + card_w)))
    py = horizontal[:, x1:x2].sum(axis=1).astype(np.float32)
    py = np.convolve(py, np.ones(5, np.float32) / 5, mode="same")
    y0, y1, y2, y3, y_score, y_conf = _fit_y(py)

    card_h = y3 - y2
    gap = y2 - y1

    # --- geometry validation -------------------------------------------------
    if not (0.40 <= card_w / max(card_h, 1e-6) <= 0.70):
        return None
    if not (0.14 <= gap / max(card_h, 1e-6) <= 0.40):
        return None
    if x_conf < 1.8 or y_conf < 1.5:
        return None
    if L0 < 0 or L0 + 4 * pitch + card_w > W + 2:
        return None
    if y3 > H + 2:
        return None

    # --- game rectangle from the reliably visible bottom row -----------------
    grid_l = L0 / W
    grid_r = (L0 + 4 * pitch + card_w) / W
    row2_top = y2 / H
    row2_bottom = y3 / H
    game_w_x = (grid_r - grid_l) / (LAYOUT["grid_right"] - LAYOUT["grid_left"])
    game_h_y = (row2_bottom - row2_top) / (LAYOUT["row2_bottom"] - LAYOUT["row2_top"])
    game_w = 0.5 * (game_w_x * W + game_h_y * H * LAYOUT["aspect"])
    game_h = game_w / LAYOUT["aspect"]
    game_x = L0 - LAYOUT["grid_left"] * game_w
    game_y = y3 - LAYOUT["row2_bottom"] * game_h

    boxes = []
    for r in range(2):
        top = y0 + r * (card_h + gap)
        for c in range(5):
            left = L0 + c * pitch
            boxes.append((left, top, left + card_w, top + card_h))

    det = GridDetection(
        boxes=boxes,
        x_edges=np.array(
            [v for c in range(5) for v in (L0 + c * pitch, L0 + c * pitch + card_w)]
        ),
        y_edges=(y0, y1, y2, y3),
        game_rect=(game_x / scale, game_y / scale, game_w / scale, game_h / scale),
        score=x_score,
        x_conf=x_conf,
        y_conf=y_conf,
        scale=scale,
        debug={
            "resized": img,
            "px": px,
            "py": py,
            "L0": L0,
            "pitch": pitch,
            "card_w": card_w,
            "card_h": card_h,
            "gap": gap,
        },
    )
    return det


def scale_boxes(det: GridDetection, inv_scale: float):
    return [
        (x1 * inv_scale, y1 * inv_scale, x2 * inv_scale, y2 * inv_scale)
        for (x1, y1, x2, y2) in det.boxes
    ]
