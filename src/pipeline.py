"""Loading-screen 暃-skin detector: grid -> border gate -> SIFT -> 2-frame confirm."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Optional
import glob
import os

import cv2
import numpy as np

from . import gate
from .grid import detect_grid
from .io_utils import imread
from .skin import SKIN_LABELS_CN, SkinMatcher


def _crop_frac(img: np.ndarray, frac: float) -> np.ndarray:
    return img[: max(1, int(round(img.shape[0] * frac)))]


@dataclass
class Hit:
    skin: str
    label_cn: str
    card_index: int
    inliers: int
    second: str
    second_inliers: int
    box: tuple[float, float, float, float]
    gate_score: float
    confirmations: int


class LoadingSkinDetector:
    def __init__(
        self,
        skin_dir: str,
        *,
        border_gate: float = gate.BORDER_GATE,
        min_inliers: int = 30,
        min_margin: float = 3.0,
        confirm_frames: int = 2,
        card_art_crop: float = 0.75,
        ref_art_crop: float = 0.70,
    ):
        refs = []
        for path in sorted(glob.glob(os.path.join(skin_dir, "*_ref.png"))):
            base = os.path.basename(path).replace("_ref.png", "")
            name = base.split("_", 1)[1] if base[:2].isdigit() else base
            refs.append((name, _crop_frac(imread(path), ref_art_crop)))
        if not refs:
            raise FileNotFoundError(f"no *_ref.png in {skin_dir!r}")
        self.matcher = SkinMatcher(refs)
        self.border_gate = border_gate
        self.min_inliers = min_inliers
        self.min_margin = min_margin
        self.confirm_frames = confirm_frames
        self.card_art_crop = card_art_crop
        self.history: deque[tuple[str, int]] = deque(maxlen=confirm_frames)
        self.latched = False
        self.last: dict = {}
        self.last_game_rect = None

    def reset(self):
        """Clear the confirmation window (call on a non-matching frame)."""
        self.history.clear()

    def reset_phase(self):
        """Clear the confirmation window and re-arm the alert latch."""
        self.history.clear()
        self.latched = False

    def process(self, frame_bgr: np.ndarray) -> Optional[Hit]:
        if self.latched:
            self.last = {"latched": True}
            return None
        det = detect_grid(frame_bgr)
        if det is None:
            self.last = {"grid": False, "gate": False}
            self.reset()
            return None

        s = det.scale
        ih, iw = frame_bgr.shape[:2]
        cards = []
        boxes = []
        for x1, y1, x2, y2 in det.boxes:
            x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
            x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
            x2, y2 = int(min(iw, round(x2))), int(min(ih, round(y2)))
            cards.append(frame_bgr[y1:y2, x1:x2])
            boxes.append((x1, y1, x2, y2))

        gate_ok, gate_score = gate.passes(cards, self.border_gate, frame=frame_bgr)
        if not gate_ok:
            self.last = {"grid": True, "gate": False, "gate_score": float(gate_score)}
            self.reset()
            return None
        self.last = {"grid": True, "gate": True, "gate_score": float(gate_score)}
        self.last_game_rect = det.game_rect
        self.last["game_rect"] = det.game_rect

        best = None
        best_second = ("", 0)
        for i, card in enumerate(cards):
            results = self.matcher.match_card(
                _crop_frac(card, self.card_art_crop), inset=0.02
            )
            top, second = results[0], results[1]
            if best is None or top.inliers > best[1].inliers:
                best = (i, top, boxes[i])
            if second.inliers > best_second[1]:
                best_second = (second.name, second.inliers)

        if best is None:
            self.reset()
            return None
        idx, top, box = best
        self.last.update(
            card_index=idx,
            best=top.name,
            inliers=int(top.inliers),
            second=best_second[0],
            second_inliers=int(best_second[1]),
        )
        if top.inliers < self.min_inliers:
            self.reset()
            return None
        if top.inliers < self.min_margin * max(1, best_second[1]):
            self.reset()
            return None

        self.history.append((top.name, idx))
        if len(self.history) < self.confirm_frames:
            return None
        # all confirmations must agree on the same skin and the same card
        if len(set(self.history)) != 1:
            self.reset()
            return None

        self.latched = True
        return Hit(
            skin=top.name,
            label_cn=SKIN_LABELS_CN.get(top.name, top.name),
            card_index=idx,
            inliers=int(top.inliers),
            second=best_second[0],
            second_inliers=int(best_second[1]),
            box=box,
            gate_score=float(gate_score),
            confirmations=len(self.history),
        )
