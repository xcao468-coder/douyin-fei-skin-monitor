"""Probe a Douyin live page with a real Chrome via Playwright.

Usage:
    python scripts/probe_browser.py https://live.douyin.com/862492571987
    python scripts/probe_browser.py URL --headful
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from playwright.sync_api import sync_playwright


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--wait", type=float, default=12.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "outputs", "browser_probe"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=not args.headful,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            locale="zh-CN",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 720},
        )
        page = context.new_page()
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        time.sleep(args.wait)
        html = page.content()
        print("title:", page.title())
        print("url:", page.url)
        print("len:", len(html))
        print("captcha:", "验证码" in html or "captcha" in html.lower())
        print("flv:", "flv_pull_url" in html)
        cookies = context.cookies()
        print("cookies:", [(c["name"], c["domain"], len(c["value"])) for c in cookies])
        with open(os.path.join(args.out, "page.html"), "w", encoding="utf-8") as f:
            f.write(html)
        page.screenshot(path=os.path.join(args.out, "page.png"), full_page=False)
        print("saved", args.out)
        if args.headful:
            input("Press Enter to close...")
        browser.close()


if __name__ == "__main__":
    main()
