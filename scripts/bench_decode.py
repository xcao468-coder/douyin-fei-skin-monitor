"""Benchmark concurrent ffmpeg decode + 1 fps scaling on a captured clip.

This isolates the stream/decoder cost from SIFT.  Run with:
    python scripts/bench_decode.py outputs/bench/live60.flv
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

from imageio_ffmpeg import get_ffmpeg_exe


def run_one(path: str, seconds: int = 10):
    cmd = [
        get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel", "info",
        "-benchmark",
        "-nostats",
        "-re",
        "-threads", "2",
        "-i", path,
        "-an",
        "-t", str(seconds),
        "-vf", "fps=1,scale=1280:720",
        "-f", "null",
        "-",
    ]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    wall = time.time() - t0
    text = p.stderr
    m = re.search(r"bench: utime=([\d.]+)s stime=([\d.]+)s", text)
    cpu = (float(m.group(1)) + float(m.group(2))) if m else 0.0
    return cpu, wall


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "outputs/bench/live60.flv"
    seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    procs = []
    for n in (1, 4, 10):
        t0 = time.time()
        procs = [subprocess.Popen(
            [
                get_ffmpeg_exe(), "-hide_banner", "-loglevel", "info",
                "-benchmark", "-nostats", "-re", "-threads", "2",
                "-i", path, "-an", "-t", str(seconds),
                "-vf", "fps=1,scale=1280:720", "-f", "null", "-",
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) for _ in range(n)]
        cpu = 0.0
        for p in procs:
            out, err = p.communicate()
            text = err.decode("utf-8", errors="replace")
            m = re.search(r"bench: utime=([\d.]+)s stime=([\d.]+)s", text)
            if m:
                cpu += float(m.group(1)) + float(m.group(2))
        wall = time.time() - t0
        print(
            f"streams={n:2d} content={seconds}s wall={wall:5.1f}s "
            f"cpu={cpu:6.1f}s avg={cpu / n:5.2f}s/stream "
            f"cpu_per_wall={cpu / wall:5.2f}",
            flush=True,
        )


if __name__ == "__main__":
    main()
