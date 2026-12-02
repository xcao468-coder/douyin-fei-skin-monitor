"""Capture a short live sequence and inspect grid/green/bag positions."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from src.douyin import load_cookies  # noqa: E402
from src.gate import MAX_GREEN, frame_border_score, green_fraction  # noqa: E402
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imwrite  # noqa: E402
from src.stream import LiveStream  # noqa: E402

RID = "49536989933"  # 无需多言
OUT = ROOT / "outputs" / "bag_live"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    print("cookies", load_cookies(str(ROOT / "outputs" / "douyin_cookies.json"), session))
    stream = LiveStream(RID, width=1280, height=720, quality="HD1", session=session)
    if not stream.open():
        print("open failed", stream.last_error)
        return
    try:
        for i in range(1, 31):
            frame = stream.read(timeout=15)
            if frame is None:
                print("no frame", i)
                break
            img = frame.image
            green = green_fraction(img)
            det = detect_grid(img)
            gate = None
            if det is not None:
                s = det.scale
                cards = []
                h, w = img.shape[:2]
                for x1, y1, x2, y2 in det.boxes:
                    x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
                    x1, y1 = int(max(0, round(x1))), int(max(0, round(y1)))
                    x2, y2 = int(min(w, round(x2))), int(min(h, round(y2)))
                    cards.append(img[y1:y2, x1:x2])
                gate = frame_border_score(cards)
            path = OUT / f"frame_{i:02d}.jpg"
            imwrite(str(path), img, 92)
            print(
                f"#{i:02d} green={green:.3f} in_game={green > MAX_GREEN} "
                f"grid={det is not None} gate={None if gate is None else round(gate, 1)} "
                f"game_rect={None if det is None else tuple(round(v, 1) for v in det.game_rect)}",
                flush=True,
            )
    finally:
        stream.close()
    print("saved", OUT)


if __name__ == "__main__":
    main()
