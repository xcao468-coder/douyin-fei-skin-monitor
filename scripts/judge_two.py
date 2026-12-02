"""Judge the two death/spectator screenshots with the monitor gates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.gate import BORDER_GATE, MAX_GREEN, frame_border_score, green_fraction  # noqa: E402
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402

FOLDER = Path.home() / "Desktop" / "\u5224\u65ad"
FILES = [
    FOLDER / "41cbd220e3d8512b8fbfb984cd4dac14.jpg",
    FOLDER / "b1c7c32488635feca4c3c9ee22afc55a.jpg",
]
OUT = ROOT / "outputs" / "judge_15"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for i, path in enumerate(FILES, 1):
        img = imread(str(path))
        if img is None:
            print("read failed", path)
            continue
        h, w = img.shape[:2]
        green = green_fraction(img)
        in_game = green > MAX_GREEN
        det = detect_grid(img)
        gate_score = None
        gate_pass = False
        boxes = []
        if det is not None:
            s = det.scale
            cards = []
            for x1, y1, x2, y2 in det.boxes:
                x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
                x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
                x2, y2 = int(min(w, round(x2))), int(min(h, round(y2)))
                cards.append(img[y1:y2, x1:x2])
                boxes.append((x1, y1, x2, y2))
            gate_score = frame_border_score(cards)
            gate_pass = gate_score >= BORDER_GATE and green <= MAX_GREEN

        if in_game:
            verdict = "游戏内"
        elif det is not None and gate_pass:
            verdict = "5×2 加载"
        else:
            verdict = "其他"

        vis = img.copy()
        if det is not None:
            for x1, y1, x2, y2 in boxes:
                cv2.rectangle(vis, (x1, y1), (x2, y2), (80, 80, 255), 2)
        label = (
            f"death{i}: green={green:.3f} in_game={in_game} "
            f"grid={det is not None} gate={gate_score if gate_score is None else round(gate_score,1)} "
            f"-> {verdict}"
        )
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
        cv2.rectangle(vis, (8, 8), (8 + tw + 16, 8 + th + 18), (0, 0, 0), -1)
        cv2.putText(vis, label, (16, 8 + th + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0, 255, 0) if in_game else (80, 80, 255), 2, cv2.LINE_AA)
        out = OUT / f"death_{i}_{path.stem}.jpg"
        imwrite(str(out), vis, 92)
        row = {
            "index": i,
            "file": path.name,
            "w": w,
            "h": h,
            "green": round(green, 4),
            "in_game": in_game,
            "grid": det is not None,
            "gate_score": None if gate_score is None else round(gate_score, 2),
            "gate_pass": gate_pass,
            "verdict": verdict,
            "annotated": str(out),
        }
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
