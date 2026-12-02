"""Regression for the three-signal phase detector."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.io_utils import imread  # noqa: E402
from src.phase import PhaseDetector  # noqa: E402


def fmt(sig):
    return f"{sig.score:.2f}@{sig.scale:.2f}" + ("*" if sig.hit else "")


def main() -> None:
    print("=== live 无需多言 frames (all should be in game) ===")
    det = PhaseDetector()
    live_dir = ROOT / "outputs" / "bag_live"
    for path in sorted(live_dir.glob("frame_*.jpg")):
        img = imread(str(path))
        if img is None:
            continue
        sig = det.signals(img)
        print(
            f"{path.name:<14} in_game={sig['in_game']} "
            f"green={sig['green']:.3f} L={fmt(sig['bag_left'])} "
            f"R={fmt(sig['bag_right'])} H={fmt(sig['hud'])}",
            flush=True,
        )

    print("\n=== 15 + 2 judgment images (one detector per image) ===")
    folder = Path.home() / "Desktop" / "\u5224\u65ad"
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        img = imread(str(path))
        if img is None:
            continue
        det = PhaseDetector()
        sig = det.signals(img)
        print(
            f"{path.name[:24]:<24} in_game={sig['in_game']} "
            f"green={sig['green']:.3f} L={fmt(sig['bag_left'])} "
            f"R={fmt(sig['bag_right'])} H={fmt(sig['hud'])}",
            flush=True,
        )


if __name__ == "__main__":
    main()
