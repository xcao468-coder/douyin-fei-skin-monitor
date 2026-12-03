"""Run the multi-room Douyin 暃-skin monitor with a Windows tray icon."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.alerts import notify_windows, play_alert_sound  # noqa: E402
from src.douyin import fetch_room, load_cookies  # noqa: E402
from src.monitor import RoomMonitor, RoomSpec, card_position, parse_web_rid  # noqa: E402
from src.pipeline import Hit, LoadingSkinDetector  # noqa: E402

SKIN_DIR = os.path.join(ROOT, "data", "skins")
ALERT_DIR = os.path.join(ROOT, "outputs", "alerts")
CONFIG_PATH = os.path.join(ROOT, "config", "rooms.json")
COOKIE_PATH = os.path.join(ROOT, "outputs", "douyin_cookies.json")
ICON_PATH = os.path.join(SKIN_DIR, "01_bipo_feiyin_ref.png")


def load_rooms(path: str) -> list[RoomSpec]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("rooms", []) if isinstance(data, dict) else data
    specs: list[RoomSpec] = []
    seen: set[str] = set()
    for item in items:
        if not item.get("enabled", True):
            continue
        url = str(item.get("url") or item.get("web_rid") or "")
        if not url:
            continue
        web_rid = parse_web_rid(url)
        if web_rid in seen:
            print(f"skip duplicate room {web_rid}", flush=True)
            continue
        seen.add(web_rid)
        specs.append(
            RoomSpec(name=str(item.get("name") or web_rid), url=url, enabled=True)
        )
    if not specs:
        raise SystemExit(f"no enabled rooms in {path}")
    if len(specs) > 10:
        raise SystemExit(f"{len(specs)} rooms requested; the limit is 10")
    return specs


def build_tray(stop_event: threading.Event, config_path: str):
    try:
        import pystray
        from PIL import Image
    except Exception as exc:
        print(f"tray unavailable: {exc}", flush=True)
        return None

    try:
        image = Image.open(ICON_PATH).convert("RGB")
        image.thumbnail((64, 64))
    except Exception:
        image = Image.new("RGB", (64, 64), (120, 20, 160))

    def open_alerts(icon, item):
        os.makedirs(ALERT_DIR, exist_ok=True)
        os.startfile(ALERT_DIR)

    def open_config(icon, item):
        os.startfile(config_path)

    def quit_app(icon, item):
        stop_event.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("打开告警目录", open_alerts),
        pystray.MenuItem("打开房间配置", open_config),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", quit_app),
    )
    return pystray.Icon("fei-skin-monitor", image, "暃皮肤监控", menu)


def notify_hit(icon, worker: RoomMonitor, hit) -> None:
    title = f"发现暃皮肤：{hit.label_cn}"
    message = (
        f"{worker.spec.name} | {card_position(hit.card_index)} | "
        f"inliers={hit.inliers}"
    )
    if icon is not None:
        try:
            icon.notify(message, title)
            icon.title = f"暃监控 - {hit.label_cn}"
            return
        except Exception:
            pass
    try:
        from winotify import Notification

        Notification(
            app_id="暃皮肤监控",
            title=title,
            msg=message,
            duration="long",
        ).show()
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=CONFIG_PATH)
    ap.add_argument("--minutes", type=float, default=0, help="stop after N minutes; 0 = forever")
    ap.add_argument("--quality", default="HD1", choices=["FULL_HD1", "HD1", "SD1", "SD2"])
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--workers", type=int, default=4, help="max concurrent SIFT detections")
    ap.add_argument("--recheck", type=float, default=50.0, help="cooldown reconnect seconds")
    ap.add_argument("--retry", type=float, default=5.0, help="offline reconnect seconds")
    ap.add_argument("--ended-retry", type=float, default=300.0, help="retry seconds for ended rooms")
    ap.add_argument("--status-interval", type=float, default=300.0)
    ap.add_argument("--save-gate", action="store_true", help="save frames that pass the border gate")
    ap.add_argument("--no-tray", action="store_true")
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--test-alert", action="store_true", help="fire one test notification and exit")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--check", action="store_true", help="only check room online status")
    args = ap.parse_args()

    specs = load_rooms(args.config)
    print(f"rooms: {len(specs)}", flush=True)
    for spec in specs:
        print(f"  {spec.name:<14} {spec.web_rid}", flush=True)

    if args.check:
        check_session = requests.Session()
        loaded = load_cookies(COOKIE_PATH, check_session)
        print(f"cookies: {loaded}", flush=True)
        for spec in specs:
            info = fetch_room(spec.web_rid, check_session)
            state = "LIVE" if info.live else "OFFLINE"
            qualities = ",".join(info.flv_urls.keys())
            print(
                f"{state:<8} {spec.name:<14} status={info.status} "
                f"qualities=[{qualities}] title={info.title[:40]} "
                f"{info.error}",
                flush=True,
            )
        return

    if args.test_alert:
        stop_event = threading.Event()
        icon = None if args.no_tray else build_tray(stop_event, args.config)
        if icon is not None:
            try:
                icon.run_detached()
            except Exception as exc:
                print(f"tray failed: {exc}", flush=True)
                icon = None
        fake_worker = type("FakeWorker", (), {"spec": specs[0]})()
        hit = Hit(
            skin="bipo_feiyin",
            label_cn="碧珀绯影",
            card_index=1,
            inliers=148,
            second="xingjie_youxia",
            second_inliers=1,
            box=(0, 0, 0, 0),
            gate_score=100.0,
            confirmations=2,
        )
        notify_hit(icon, fake_worker, hit)
        if not args.no_sound:
            play_alert_sound()
        time.sleep(3.0)
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
        print("test alert sent", flush=True)
        return

    os.makedirs(ALERT_DIR, exist_ok=True)
    stop_event = threading.Event()
    detect_sem = threading.Semaphore(max(1, args.workers))

    icon = None if args.no_tray else build_tray(stop_event, args.config)
    if icon is not None:
        try:
            icon.run_detached()
        except Exception as exc:
            print(f"tray failed: {exc}", flush=True)
            icon = None

    def detector_factory() -> LoadingSkinDetector:
        return LoadingSkinDetector(SKIN_DIR)

    def on_hit(worker: RoomMonitor, frame, hit, snapshot: str) -> None:
        notify_hit(icon, worker, hit)
        if not args.no_sound:
            play_alert_sound()

    last_attention: dict[str, float] = {}

    def on_status(worker: RoomMonitor, status: str) -> None:
        text = status.lower()
        if "captcha" in text:
            kind, title = "captcha", "直播监控需要验证码"
            message = (
                f"{worker.spec.name} 需要滑块验证码，请到界面点"
                "「验证码 / 刷新 Cookie」。"
            )
            cooldown = 300.0
        elif "stream lost" in text:
            kind, title = "stream", "直播流中断"
            message = f"{worker.spec.name} 直播流中断，正在自动重连。"
            cooldown = 120.0
        elif "offline" in text and "room ended" not in text:
            kind, title = "offline", "直播间断开"
            message = f"{worker.spec.name} 直播间断开：{status}"
            cooldown = 120.0
        else:
            return
        now = time.time()
        if now - last_attention.get(kind, 0.0) < cooldown:
            return
        last_attention[kind] = now
        notify_windows(title, message)

    workers = [
        RoomMonitor(
            spec,
            detector_factory,
            on_hit,
            stop_event,
            alert_dir=ALERT_DIR,
            detect_sem=detect_sem,
            quality=args.quality,
            width=args.width,
            height=args.height,
            retry_seconds=args.retry,
            ended_retry_seconds=args.ended_retry,
            recheck_seconds=args.recheck,
            save_gate_dir=os.path.join(ROOT, "outputs", "gate") if args.save_gate else None,
            cookie_path=COOKIE_PATH,
            verbose=args.verbose,
            on_status=on_status,
        )
        for spec in specs
    ]
    for worker in workers:
        worker.start()

    deadline = time.time() + args.minutes * 60 if args.minutes > 0 else None
    next_status = time.time() + min(args.status_interval, 60.0)
    print(f"monitoring started at {time.strftime('%H:%M:%S')}", flush=True)
    try:
        while not stop_event.is_set():
            if deadline is not None and time.time() >= deadline:
                print("time limit reached", flush=True)
                break
            stop_event.wait(1.0)
            if time.time() >= next_status:
                print("---- status ----", flush=True)
                for worker in workers:
                    print(
                        f"  {worker.spec.name:<14} {worker.status_line()}",
                        flush=True,
                    )
                next_status = time.time() + args.status_interval
    except KeyboardInterrupt:
        print("interrupted", flush=True)
    finally:
        stop_event.set()
        for worker in workers:
            worker.request_stop()
        for worker in workers:
            worker.join(timeout=10)
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
        print("monitor stopped", flush=True)


if __name__ == "__main__":
    main()
