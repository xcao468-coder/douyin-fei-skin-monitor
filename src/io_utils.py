"""Unicode-safe OpenCV file I/O (Windows paths with Chinese characters)."""

from __future__ import annotations

import numpy as np
import cv2


def imread(path: str, flags: int = cv2.IMREAD_COLOR):
    data = np.fromfile(path, dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def imwrite(path: str, image: np.ndarray, quality: int = 90) -> bool:
    ext = path.rsplit(".", 1)[-1].lower()
    params = []
    if ext in ("jpg", "jpeg"):
        params = [cv2.IMWRITE_JPEG_QUALITY, quality]
    ok, buf = cv2.imencode("." + ext, image, params)
    if not ok:
        return False
    buf.tofile(path)
    return True
