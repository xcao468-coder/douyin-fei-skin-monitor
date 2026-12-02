"""Interactive Douyin captcha session for the web dashboard.

Playwright owns a real Chrome window.  The dashboard shows JPEG screenshots
and forwards mouse drags/clicks to the same page, so the user can solve the
slider inside the web UI.  Once the room page loads, the full cookie jar is
saved for the requests-based monitor.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from typing import Optional

from playwright.sync_api import sync_playwright

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class CaptchaSession:
    def __init__(
        self,
        out_path: str,
        profile_dir: str,
        *,
        headless: bool = False,
        timeout_seconds: float = 600.0,
    ):
        self.out_path = out_path
        self.profile_dir = profile_dir
        self.headless = headless
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._cmd: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._frame: Optional[bytes] = None
        self._status = "idle"
        self._message = ""
        self._updated = time.time()
        self._stop = threading.Event()

    # --------------------------------------------------------------- public
    def status(self) -> dict:
        with self._lock:
            return {
                "status": self._status,
                "message": self._message,
                "updated": self._updated,
            }

    def frame(self) -> Optional[bytes]:
        with self._lock:
            return self._frame

    def start(self, url: str) -> None:
        self.stop(wait=True)
        self._stop = threading.Event()
        self._frame = None
        self._set("starting", f"打开验证页: {url}")
        self._thread = threading.Thread(
            target=self._run, args=(url,), name="captcha", daemon=True
        )
        self._thread.start()

    def stop(self, wait: bool = False) -> None:
        self._stop.set()
        self._cmd.put(("stop",))
        thread = self._thread
        if wait and thread is not None and thread.is_alive():
            thread.join(timeout=6)

    def drag(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._cmd.put(("drag", x1, y1, x2, y2))

    def click(self, x: float, y: float) -> None:
        self._cmd.put(("click", x, y))

    # --------------------------------------------------------------- thread
    def _set(self, status: str, message: str = "") -> None:
        with self._lock:
            self._status = status
            self._message = message
            self._updated = time.time()

    def _run(self, url: str) -> None:
        try:
            with sync_playwright() as p:
                ctx = p.chromium.launch_persistent_context(
                    self.profile_dir,
                    channel="chrome",
                    headless=self.headless,
                    locale="zh-CN",
                    user_agent=UA,
                    viewport={"width": 1280, "height": 800},
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--disable-background-timer-throttling",
                        "--disable-backgrounding-occluded-windows",
                        "--disable-renderer-backgrounding",
                    ],
                )
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                try:
                    page.bring_to_front()
                except Exception:
                    pass
                self._set("waiting", "等待验证码页面")
                deadline = time.time() + self.timeout_seconds
                last_shot = 0.0
                last_check = 0.0
                while not self._stop.is_set() and time.time() < deadline:
                    self._drain(page)
                    now = time.time()
                    if now - last_shot >= 0.7:
                        try:
                            shot = page.screenshot(type="jpeg", quality=72)
                            with self._lock:
                                self._frame = shot
                        except Exception:
                            pass
                        last_shot = now
                    if now - last_check >= 1.0:
                        title = page.title()
                        last_check = now
                        if "验证码" in title:
                            self._set("captcha", "请拖动滑块完成验证")
                        elif title:
                            html = page.content()
                            if "roomStore" in html or "flv_pull_url" in html:
                                cookies = ctx.cookies()
                                os.makedirs(
                                    os.path.dirname(self.out_path), exist_ok=True
                                )
                                with open(self.out_path, "w", encoding="utf-8") as f:
                                    json.dump(cookies, f, ensure_ascii=False, indent=1)
                                self._set(
                                    "passed",
                                    f"验证通过，已保存 {len(cookies)} 个 Cookie",
                                )
                                try:
                                    page.screenshot(
                                        path=os.path.join(
                                            os.path.dirname(self.out_path),
                                            "captcha_passed.png",
                                        )
                                    )
                                except Exception:
                                    pass
                                return
                            self._set("waiting", f"页面已打开: {title}")
                    time.sleep(0.05)
                self._set("failed", "验证超时或已停止")
                ctx.close()
        except Exception as exc:
            self._set("failed", f"{type(exc).__name__}: {exc}")

    def _drain(self, page) -> None:
        while True:
            try:
                cmd = self._cmd.get_nowait()
            except queue.Empty:
                return
            if cmd[0] == "stop":
                return
            try:
                if cmd[0] == "drag":
                    _, x1, y1, x2, y2 = cmd
                    page.mouse.move(x1, y1)
                    page.mouse.down()
                    page.mouse.move(x2, y2, steps=25)
                    page.mouse.up()
                elif cmd[0] == "click":
                    _, x, y = cmd
                    page.mouse.click(x, y)
            except Exception:
                pass
