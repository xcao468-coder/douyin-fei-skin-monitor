"""Three-signal in-game phase detector.

The loading detector is the only place allowed to establish the game rectangle;
during gameplay we combine three cheap signals:

* central green fraction (the old heuristic);
* gold-bag HUD icon, searched in both the left HUD and the top-right corner;
* the top-right match clock + FPS block.

The bag moves between streamers/UI layouts, and the top-right text changes
scale when the streamer crops the game, so each signal is searched in a broad
ROI with a multi-scale edge template.  A room's first successful probe locks
the scale/position hints for subsequent probes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
from typing import Optional

import cv2
import numpy as np

from .gate import MAX_GREEN, green_fraction
from .io_utils import imread

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES = ROOT / "data" / "templates"

BAG_THRESHOLD = 0.60
HUD_THRESHOLD = 0.55
MIN_BAG_SCALE = 0.90
SCALES = (0.50, 0.60, 0.70, 0.80, 0.90, 1.00, 1.10, 1.20)


@dataclass
class Signal:
    score: float = 0.0
    scale: float = 0.0
    box: tuple[int, int, int, int] = (0, 0, 0, 0)
    hit: bool = False


def _edge(gray: np.ndarray) -> np.ndarray:
    return cv2.Canny(gray, 60, 160)


class PhaseDetector:
    def __init__(self, templates_dir: Optional[str] = None):
        base = Path(templates_dir) if templates_dir else DEFAULT_TEMPLATES
        self.fps = self._load(base / "fps.png")
        self.bag_left = self._load(base / "bag_left.png")
        self.bag_right = self._load(base / "bag_right.png")
        self._edge_cache: dict[tuple[str, float], np.ndarray] = {}
        # Per-room hints: last successful match location/scale.
        self.hints: dict[str, tuple[float, float, float, float]] = {}

    @staticmethod
    def _load(path: Path) -> Optional[np.ndarray]:
        img = imread(str(path))
        if img is None:
            return None
        return _edge(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))

    @staticmethod
    def _scaled(template: np.ndarray, scale: float) -> np.ndarray:
        if abs(scale - 1.0) < 1e-6:
            return template
        return cv2.resize(
            template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )

    def _match(
        self,
        image_gray: np.ndarray,
        template: Optional[np.ndarray],
        name: str,
        scales,
        threshold: float,
    ) -> Signal:
        if template is None or image_gray.size == 0:
            return Signal()
        edge = _edge(image_gray)
        best = Signal()
        for scale in scales:
            key = (name, round(scale, 2))
            tpl = self._edge_cache.get(key)
            if tpl is None:
                tpl = self._scaled(template, scale)
                self._edge_cache[key] = tpl
            if tpl.shape[0] >= edge.shape[0] or tpl.shape[1] >= edge.shape[1]:
                continue
            res = cv2.matchTemplate(edge, tpl, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            if mx > best.score:
                best = Signal(
                    score=float(mx),
                    scale=float(scale),
                    box=(loc[0], loc[1], tpl.shape[1], tpl.shape[0]),
                    hit=float(mx) >= threshold,
                )
        return best

    def _roi_signals(
        self,
        gray: np.ndarray,
        template: Optional[np.ndarray],
        name: str,
        roi_box: tuple[float, float, float, float],
        threshold: float,
        min_scale: float = 0.0,
    ) -> Signal:
        h, w = gray.shape[:2]
        x1, y1, x2, y2 = roi_box
        rx1, ry1 = int(w * x1), int(h * y1)
        rx2, ry2 = int(w * x2), int(h * y2)
        roi = gray[ry1:ry2, rx1:rx2]
        hint = self.hints.get(name)
        scales = SCALES
        if hint:
            hs = hint[4] if len(hint) > 4 else hint[3]
            # Keep a small neighbourhood around the hinted scale.
            scales = tuple(
                s for s in (hs * 0.95, hs, hs * 1.05) if 0.4 <= s <= 1.4
            ) or SCALES
        sig = self._match(roi, template, name, scales, threshold)
        if hint and sig.score < threshold:
            # The room's layout/scale may have changed; fall back to a broad
            # multi-scale search before giving up.
            sig = self._match(roi, template, name, SCALES, threshold)
        if min_scale and sig.scale < min_scale:
            sig.hit = False
        if sig.hit:
            # Remember the current scale and absolute location for this room.
            self.hints[name] = (
                sig.box[0] + rx1,
                sig.box[1] + ry1,
                sig.box[2],
                sig.box[3],
                sig.scale,
            )
        sig.box = (
            sig.box[0] + rx1,
            sig.box[1] + ry1,
            sig.box[2],
            sig.box[3],
        )
        return sig

    @staticmethod
    def _intersect(
        roi: tuple[float, float, float, float],
        game_rect: Optional[tuple[float, float, float, float]],
        frame_w: int,
        frame_h: int,
    ) -> tuple[float, float, float, float]:
        if not game_rect:
            return roi
        gx, gy, gw, gh = game_rect
        if gw <= 0 or gh <= 0:
            return roi
        gx1, gy1 = max(0.0, gx), max(0.0, gy)
        gx2, gy2 = min(frame_w, gx + gw), min(frame_h, gy + gh)
        if gx2 <= gx1 or gy2 <= gy1:
            return roi
        x1, y1, x2, y2 = roi
        ix1 = max(x1, gx1 / frame_w)
        iy1 = max(y1, gy1 / frame_h)
        ix2 = min(x2, gx2 / frame_w)
        iy2 = min(y2, gy2 / frame_h)
        if ix2 <= ix1 or iy2 <= iy1:
            return roi
        return (ix1, iy1, ix2, iy2)

    def signals(
        self,
        frame_bgr: np.ndarray,
        game_rect: Optional[tuple[float, float, float, float]] = None,
    ) -> dict:
        h, w = frame_bgr.shape[:2]
        # Normalise to 1280 px width so templates have a stable scale.
        if w != 1280:
            frame = cv2.resize(
                frame_bgr, (1280, int(round(h * 1280 / w))), interpolation=cv2.INTER_AREA
            )
        else:
            frame = frame_bgr
        hh, ww = frame.shape[:2]
        if game_rect and (ww != w or hh != h):
            sx, sy = ww / w, hh / h
            gx, gy, gw, gh = game_rect
            game_rect = (gx * sx, gy * sy, gw * sx, gh * sy)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        green = green_fraction(frame)
        left_roi = self._intersect((0.00, 0.18, 0.27, 0.64), game_rect, ww, hh)
        right_roi = self._intersect((0.74, 0.01, 1.00, 0.26), game_rect, ww, hh)
        hud_roi = self._intersect((0.54, 0.00, 0.99, 0.20), game_rect, ww, hh)

        bag_l = self._roi_signals(
            gray, self.bag_left, "bag_left", left_roi, BAG_THRESHOLD, MIN_BAG_SCALE
        )
        bag_r = self._roi_signals(
            gray, self.bag_right, "bag_right", right_roi, BAG_THRESHOLD, MIN_BAG_SCALE
        )
        hud = self._roi_signals(gray, self.fps, "hud", hud_roi, HUD_THRESHOLD)

        in_game = green > MAX_GREEN or bag_l.hit or bag_r.hit or hud.hit
        return {
            "in_game": bool(in_game),
            "green": float(green),
            "bag_left": bag_l,
            "bag_right": bag_r,
            "hud": hud,
        }
