"""Open a headed Chrome for Douyin's slider captcha and save cookies.

The user completes the slider once in the visible window.  The script then
writes the full cookie jar (including HttpOnly cookies) to JSON so the
requests-based monitor can reuse the validated session.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from playwright.sync_api import sync_playwright

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?", default="https://live.douyin.com/862492571987")
    ap.add_argument("--seconds", type=float, default=180.0)
    ap.add_argument("--profile", default=os.path.join(ROOT, "outputs", "chrome_profile"))
    ap.add_argument("--out", default=os.path.join(ROOT, "outputs", "douyin_cookies.json"))
    args = ap.parse_args()
    os.makedirs(args.profile, exist_ok=True)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            args.profile,
            channel="chrome",
            headless=False,
            locale="zh-CN",
            user_agent=UA,
            viewport={"width": 1280, "height": 800},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + args.seconds
        ok = False
        while time.time() < deadline:
            title = page.title()
            html = page.content()
            ok = ("验证码" not in title) and (
                "flv_pull_url" in html or "roomStore" in html
            )
            print(
                f"[{time.strftime('%H:%M:%S')}] title={title!r} "
                f"len={len(html)} ok={ok}",
                flush=True,
            )
            if ok:
                break
            page.wait_for_timeout(5000)

        cookies = ctx.cookies()
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(cookies, f, ensure_ascii=False, indent=1)
        try:
            page.screenshot(path=os.path.join(ROOT, "outputs", "captcha_result.png"))
        except Exception:
            pass
        print("cookies:", [(c["name"], c["domain"]) for c in cookies], flush=True)
        print("saved:", args.out, "ok=", ok, flush=True)
        ctx.close()


if __name__ == "__main__":
    main()
