"""Live 1 fps monitor on a Douyin FLV stream (validation harness)."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imageio_ffmpeg import get_ffmpeg_exe  # noqa: E402
from src.io_utils import imwrite  # noqa: E402
from src.pipeline import LoadingSkinDetector  # noqa: E402

W, H = 1280, 720


def extract_flv(path: str) -> str:
    s = open(path, encoding="utf-8", errors="ignore").read()
    for m in re.finditer(r'flv_pull_url\\":\{(.*?)\}', s):
        for k, u in re.findall(r'\\"([A-Z0-9_]+)\\":\\"(.*?)\\"', m.group(1)):
            if k != "FULL_HD1":
                continue
            u = u.replace("\\u0026", "&").replace("\\/", "/")
            if "_hiqu" not in u:
                return u
    raise SystemExit("no FLV URL found")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--out", default=os.path.join(ROOT, "outputs", "live_monitor"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    url = extract_flv(args.html)
    ff = get_ffmpeg_exe()
    cmd = [
        ff, "-hide_banner", "-loglevel", "error",
        "-rw_timeout", "15000000",
        "-i", url,
        "-vf", f"fps=1,scale={W}:{H}",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ]
    print("starting ffmpeg", time.strftime("%H:%M:%S"), flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=W * H * 3)
    det = LoadingSkinDetector(os.path.join(ROOT, "data", "skins"))
    total = int(args.minutes * 60)
    frame_bytes = W * H * 3
    saved_gate = 0
    t0 = time.time()

    try:
        for i in range(total):
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                print("stream ended / ffmpeg stopped", flush=True)
                break
            frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
            hit = det.process(frame)
            last = det.last
            if hit is not None:
                vis = frame.copy()
                x1, y1, x2, y2 = map(int, map(round, hit.box))
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 4)
                cv2.putText(
                    vis,
                    f"{hit.skin} inl={hit.inliers}",
                    (max(5, x1 - 80), max(30, y1 - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 0, 255),
                    2,
                    cv2.LINE_AA,
                )
                name = f"ALERT_{i:04d}_{hit.skin}_{hit.inliers}.jpg"
                imwrite(os.path.join(args.out, name), vis)
                print(
                    f"[{i:4d}] HIT {hit.skin} card={hit.card_index} inl={hit.inliers} "
                    f"gate={hit.gate_score:.1f} -> {name}",
                    flush=True,
                )
            elif last.get("gate"):
                saved_gate += 1
                name = f"LOADING_{i:04d}_{last.get('best')}_{last.get('inliers')}.jpg"
                imwrite(os.path.join(args.out, name), frame)
                print(
                    f"[{i:4d}] gate pass score={last.get('gate_score'):.1f} "
                    f"best={last.get('best')} inl={last.get('inliers')} -> {name}",
                    flush=True,
                )
            elif i % 30 == 0:
                print(
                    f"[{i:4d}] t={time.time()-t0:5.0f}s grid={last.get('grid')} "
                    f"score={last.get('gate_score', 0):.1f} saved_gate={saved_gate}",
                    flush=True,
                )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("done", time.strftime("%H:%M:%S"), flush=True)


if __name__ == "__main__":
    main()
