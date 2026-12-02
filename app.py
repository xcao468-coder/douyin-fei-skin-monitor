"""Local web dashboard for the Douyin 暃-skin monitor."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from src.captcha import CaptchaSession  # noqa: E402
from src.service import MonitorService  # noqa: E402

CONFIG_PATH = os.path.join(ROOT, "config", "rooms.json")
COOKIE_PATH = os.path.join(ROOT, "outputs", "douyin_cookies.json")
ALERT_DIR = os.path.join(ROOT, "outputs", "alerts")
SKIN_DIR = os.path.join(ROOT, "data", "skins")
CAPTCHA_PROFILE = os.path.join(ROOT, "outputs", "captcha_profile")

service = MonitorService(
    CONFIG_PATH,
    COOKIE_PATH,
    ALERT_DIR,
    SKIN_DIR,
    quality="HD1",
    width=1280,
    height=720,
    workers=4,
    retry_seconds=60.0,
    ended_retry_seconds=300.0,
    recheck_seconds=50.0,
)
captcha = CaptchaSession(COOKIE_PATH, CAPTCHA_PROFILE, headless=False)

app = Flask(
    __name__,
    template_folder=os.path.join(ROOT, "templates"),
    static_folder=os.path.join(ROOT, "static"),
)


def _default_captcha_url() -> str:
    status = service.status()
    for room in status.get("rooms", []):
        if str(room.get("state", "")).startswith("watching"):
            return room["url"]
    rooms = service.rooms_config()
    for room in rooms:
        if room.get("enabled"):
            return room["url"]
    return rooms[0]["url"] if rooms else "https://live.douyin.com/"


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    data = service.status()
    data["captcha"] = captcha.status()
    data["default_captcha_url"] = _default_captcha_url()
    return jsonify(data)


@app.get("/api/rooms")
def api_rooms():
    return jsonify({"rooms": service.rooms_config()})


@app.post("/api/rooms")
def api_save_rooms():
    payload = request.get_json(silent=True) or {}
    try:
        rooms = service.save_rooms(payload.get("rooms", []))
        return jsonify({"ok": True, "rooms": rooms})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/monitor/start")
def api_start():
    ok = service.start()
    return jsonify({"ok": ok, "running": service.is_running()})


@app.post("/api/monitor/stop")
def api_stop():
    service.stop()
    return jsonify({"ok": True, "running": False})


@app.post("/api/monitor/restart")
def api_restart():
    service.restart()
    return jsonify({"ok": True, "running": service.is_running()})


@app.post("/api/captcha/start")
def api_captcha_start():
    payload = request.get_json(silent=True) or {}
    url = str(payload.get("url") or _default_captcha_url()).strip()
    if not url:
        return jsonify({"ok": False, "error": "no room URL"}), 400
    if service.is_running():
        service.stop()
    captcha.start(url)
    return jsonify({"ok": True, "status": captcha.status()})


@app.post("/api/captcha/stop")
def api_captcha_stop():
    captcha.stop(wait=False)
    return jsonify({"ok": True})


@app.get("/api/captcha/frame")
def api_captcha_frame():
    frame = captcha.frame()
    if frame is None:
        return Response(status=204)
    return Response(frame, mimetype="image/jpeg")


@app.post("/api/captcha/drag")
def api_captcha_drag():
    payload = request.get_json(silent=True) or {}
    try:
        captcha.drag(
            float(payload.get("x1", 0)),
            float(payload.get("y1", 0)),
            float(payload.get("x2", 0)),
            float(payload.get("y2", 0)),
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True})


@app.post("/api/captcha/click")
def api_captcha_click():
    payload = request.get_json(silent=True) or {}
    try:
        captcha.click(float(payload.get("x", 0)), float(payload.get("y", 0)))
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True})


@app.get("/alerts/<path:name>")
def alerts(name: str):
    return send_from_directory(ALERT_DIR, name)


def _free_port(start: int) -> int:
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-autostart", action="store_true")
    args = ap.parse_args()
    port = _free_port(args.port)

    if not args.no_autostart:
        service.start()

    if not args.no_browser:
        threading.Timer(
            1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")
        ).start()
    try:
        app.run(
            host="127.0.0.1",
            port=port,
            threaded=True,
            debug=False,
            use_reloader=False,
        )
    finally:
        captcha.stop(wait=False)
        service.stop()


if __name__ == "__main__":
    main()
