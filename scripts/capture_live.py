"""Capture 1 fps frames from a Douyin live FLV URL."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from imageio_ffmpeg import get_ffmpeg_exe  # noqa: E402


def extract_flv(path: str, quality: str = "FULL_HD1") -> str:
    s = open(path, encoding="utf-8", errors="ignore").read()
    for m in re.finditer(r'flv_pull_url\\":\{(.*?)\}', s):
        block = m.group(1)
        for k, u in re.findall(r'\\"([A-Z0-9_]+)\\":\\"(.*?)\\"', block):
            if k != quality:
                continue
            u = u.replace("\\u0026", "&").replace("\\/", "/")
            if "_hiqu" in u:
                continue
            return u
    raise SystemExit("no FLV URL found")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("out_dir")
    ap.add_argument("--frames", type=int, default=20)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    url = extract_flv(args.html)
    ff = get_ffmpeg_exe()
    cmd = [
        ff, "-hide_banner", "-loglevel", "warning",
        "-rw_timeout", "15000000",
        "-i", url,
        "-vf", "fps=1",
        "-frames:v", str(args.frames),
        "-q:v", "2",
        os.path.join(args.out_dir, "frame_%03d.jpg"),
    ]
    print("capturing", args.frames, "frames to", args.out_dir)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=args.frames * 5 + 30)
    print("rc", p.returncode)
    if p.stderr.strip():
        print(p.stderr[-2000:])


if __name__ == "__main__":
    main()
