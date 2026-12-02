"""Probe Douyin live FLV URLs extracted from a saved room page."""

from __future__ import annotations

import re
import subprocess
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from imageio_ffmpeg import get_ffmpeg_exe  # noqa: E402


def extract_urls(path: str):
    s = open(path, encoding="utf-8", errors="ignore").read()
    out = []
    for m in re.finditer(r'flv_pull_url\\":\{(.*?)\}', s):
        block = m.group(1)
        for k, u in re.findall(r'\\"([A-Z0-9_]+)\\":\\"(.*?)\\"', block):
            u = u.replace("\\u0026", "&").replace("\\/", "/")
            if (k, u) not in out:
                out.append((k, u))
    return out


def probe(url):
    ff = get_ffmpeg_exe()
    cmd = [
        ff, "-hide_banner", "-loglevel", "info",
        "-rw_timeout", "15000000",
        "-i", url, "-t", "5", "-f", "null", "-",
    ]
    print("$", " ".join(cmd[:6]), "...")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    text = p.stderr
    for line in text.splitlines():
        if any(k in line for k in ("Input #", "Stream #", "Duration", "Video:", "Audio:", "frame=", "error", "Error", "failed")):
            print("  ", line[:300])
    return p.returncode


def main():
    path = sys.argv[1]
    urls = extract_urls(path)
    seen = set()
    for k, u in urls:
        if k != "FULL_HD1" or u in seen:
            continue
        seen.add(u)
        print("===", k, u[:120])
        rc = probe(u)
        print("rc", rc)
        if len(seen) >= 2:
            break


if __name__ == "__main__":
    main()
