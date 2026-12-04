"""Alert snapshots and the Windows alert sound."""

from __future__ import annotations

import os
import re
import threading
import time

import cv2
import numpy as np

from .io_utils import imwrite
from .pipeline import Hit


def _safe_name(text: str) -> str:
    # Keep Chinese room names; only remove characters Windows forbids in paths.
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")
    return text[:40] or "room"


def save_alert(
    frame_bgr: np.ndarray,
    room_name: str,
    hit: Hit,
    out_dir: str,
    quality: int = 92,
) -> str:
    """Draw the matched card and save the full frame; return the file path."""
    os.makedirs(out_dir, exist_ok=True)
    vis = frame_bgr.copy()
    x1, y1, x2, y2 = (int(round(v)) for v in hit.box)
    cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 4)
    row = "上" if hit.card_index < 5 else "下"
    col = hit.card_index % 5 + 1
    label = (
        f"{room_name} | {hit.label_cn} | {row}排第{col}张 | "
        f"{hit.skin} | inliers={hit.inliers}"
    )
    try:
        from PIL import Image, ImageDraw, ImageFont

        pil = Image.fromarray(cv2.cvtColor(vis, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil)
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 26)
        width = int(draw.textlength(label, font=font))
        draw.rectangle([8, 8, 8 + width + 16, 8 + 38], fill=(0, 0, 0))
        draw.text((16, 12), label, font=font, fill=(0, 0, 255))
        vis = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    except Exception:
        cv2.putText(
            vis,
            f"{room_name} {hit.skin} inl={hit.inliers}",
            (8, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 0, 255),
            2,
            cv2.LINE_AA,
        )

    stamp = time.strftime("%Y%m%d_%H%M%S")
    name = f"{stamp}_{_safe_name(room_name)}_{hit.skin}_{hit.inliers}.jpg"
    path = os.path.join(out_dir, name)
    imwrite(path, vis, quality=quality)
    return path


def play_alert_sound() -> None:
    """Play a short, noticeable siren without blocking the caller."""
    try:
        import winsound
    except Exception:
        return

    def _run() -> None:
        try:
            for freq, ms in ((1568, 180), (1175, 140), (1568, 180), (1175, 140), (2093, 320)):
                winsound.Beep(freq, ms)
        except Exception:
            pass

    threading.Thread(target=_run, name="alert-sound", daemon=True).start()


def notify_windows(title: str, message: str, sound: bool = True) -> bool:
    """Push a Windows Toast (and optionally a system sound)."""
    ok = False
    try:
        from winotify import Notification

        Notification(
            app_id="暃直播监控",
            title=title,
            msg=message,
            duration="long",
        ).show()
        ok = True
    except Exception:
        pass
    if sound:
        try:
            import winsound

            winsound.PlaySound(
                "SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC
            )
        except Exception:
            pass
    return ok
