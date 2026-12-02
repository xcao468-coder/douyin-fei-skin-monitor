"""Shared monitor service used by both the CLI and the web dashboard."""

from __future__ import annotations

from collections import deque
import json
import os
import threading
import time
from typing import Optional

from .alerts import play_alert_sound
from .monitor import RoomMonitor, RoomSpec, card_position, parse_web_rid
from .pipeline import Hit, LoadingSkinDetector


class MonitorService:
    def __init__(
        self,
        config_path: str,
        cookie_path: str,
        alert_dir: str,
        skin_dir: str,
        *,
        quality: str = "HD1",
        width: int = 1280,
        height: int = 720,
        workers: int = 4,
        retry_seconds: float = 60.0,
        ended_retry_seconds: float = 300.0,
        recheck_seconds: float = 50.0,
    ):
        self.config_path = config_path
        self.cookie_path = cookie_path
        self.alert_dir = alert_dir
        self.skin_dir = skin_dir
        self.quality = quality
        self.width = width
        self.height = height
        self.workers_count = workers
        self.retry_seconds = retry_seconds
        self.ended_retry_seconds = ended_retry_seconds
        self.recheck_seconds = recheck_seconds

        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._sem = threading.Semaphore(max(1, workers))
        self._workers: dict[str, RoomMonitor] = {}
        self._running = False
        self.logs: deque[str] = deque(maxlen=500)
        self.hits: deque[dict] = deque(maxlen=80)
        self.specs: list[RoomSpec] = []
        self._load_specs()
        self._load_hits()

    # --------------------------------------------------------------- config
    def _load_specs(self) -> None:
        specs: list[RoomSpec] = []
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, encoding="utf-8") as f:
                    data = json.load(f)
                items = data.get("rooms", []) if isinstance(data, dict) else data
                for item in items:
                    url = str(item.get("url") or item.get("web_rid") or "")
                    if not url:
                        continue
                    try:
                        web_rid = parse_web_rid(url)
                    except ValueError:
                        continue
                    specs.append(
                        RoomSpec(
                            name=str(item.get("name") or web_rid),
                            url=url,
                            enabled=bool(item.get("enabled", True)),
                        )
                    )
            except Exception as exc:
                self._log(f"load config failed: {exc}")
        self.specs = specs

    def rooms_config(self) -> list[dict]:
        with self._lock:
            return [
                {"name": s.name, "url": s.url, "enabled": s.enabled}
                for s in self.specs
            ]

    def save_rooms(self, items: list[dict]) -> list[dict]:
        if not isinstance(items, list):
            raise ValueError("rooms must be a list")
        if len(items) > 10:
            raise ValueError("最多 10 个房间")
        specs: list[RoomSpec] = []
        seen: set[str] = set()
        for item in items:
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            web_rid = parse_web_rid(url)
            if web_rid in seen:
                raise ValueError(f"重复房间: {web_rid}")
            seen.add(web_rid)
            specs.append(
                RoomSpec(
                    name=str(item.get("name") or web_rid).strip() or web_rid,
                    url=url,
                    enabled=bool(item.get("enabled", True)),
                )
            )
        if not specs:
            raise ValueError("至少保留一个房间")
        payload = {
            "rooms": [
                {"name": s.name, "url": s.url, "enabled": s.enabled}
                for s in specs
            ]
        }
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        tmp = self.config_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.config_path)
        with self._lock:
            self.specs = specs
        self._log(f"config saved: {len(specs)} rooms")
        if self._running:
            self.restart()
        return self.rooms_config()

    # --------------------------------------------------------------- monitor
    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            self._stop = threading.Event()
            enabled = [s for s in self.specs if s.enabled]
            if not enabled:
                self._log("no enabled rooms")
                return False
            self._workers = {}
            for spec in enabled:
                worker = RoomMonitor(
                    spec,
                    self._detector_factory,
                    self._on_hit,
                    self._stop,
                    alert_dir=self.alert_dir,
                    detect_sem=self._sem,
                    quality=self.quality,
                    width=self.width,
                    height=self.height,
                    retry_seconds=self.retry_seconds,
                    ended_retry_seconds=self.ended_retry_seconds,
                    recheck_seconds=self.recheck_seconds,
                    cookie_path=self.cookie_path,
                    log_sink=self._log,
                )
                self._workers[spec.web_rid] = worker
            for worker in self._workers.values():
                worker.start()
            self._running = True
        self._log(f"monitor started ({len(self._workers)} rooms)")
        return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._stop.set()
            workers = list(self._workers.values())
        for worker in workers:
            worker.request_stop()
        for worker in workers:
            worker.join(timeout=10)
        with self._lock:
            self._workers = {}
            self._running = False
        self._log("monitor stopped")

    def restart(self) -> None:
        self.stop()
        self.start()

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    # --------------------------------------------------------------- status
    def status(self) -> dict:
        with self._lock:
            running = self._running
            specs = list(self.specs)
            workers = dict(self._workers)
            hits = list(self.hits)
            logs = list(self.logs)
        rooms: list[dict] = []
        for spec in specs:
            worker = workers.get(spec.web_rid)
            if worker is not None:
                rooms.append(worker.snapshot())
            else:
                state = "disabled" if not spec.enabled else ("stopped" if not running else "starting")
                rooms.append(
                    {
                        "name": spec.name,
                        "url": spec.url,
                        "enabled": spec.enabled,
                        "state": state,
                        "gate_score": None,
                        "best": None,
                        "inliers": None,
                        "last_hit": None,
                    }
                )
        return {
            "running": running,
            "rooms": rooms,
            "hits": hits,
            "logs": logs[-200:],
        }

    # --------------------------------------------------------------- helpers
    def _detector_factory(self) -> LoadingSkinDetector:
        return LoadingSkinDetector(self.skin_dir)

    def _on_hit(
        self, worker: RoomMonitor, frame, hit: Hit, snapshot: str
    ) -> None:
        record = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "room": worker.spec.name,
            "url": worker.spec.url,
            "skin": hit.skin,
            "label_cn": hit.label_cn,
            "position": card_position(hit.card_index),
            "inliers": hit.inliers,
            "snapshot": snapshot,
        }
        with self._lock:
            self.hits.appendleft(record)
        play_alert_sound()
        self._log(
            f"HIT {hit.label_cn} {card_position(hit.card_index)} "
            f"inliers={hit.inliers} -> {snapshot or 'no snapshot'}"
        )

    def _log(self, line: str) -> None:
        with self._lock:
            self.logs.append(line)
        print(line, flush=True)

    def _load_hits(self) -> None:
        path = os.path.join(self.alert_dir, "hits.jsonl")
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()[-40:]
            records = []
            for line in lines:
                try:
                    records.append(json.loads(line))
                except Exception:
                    pass
            with self._lock:
                for record in reversed(records):
                    self.hits.append(record)
        except Exception:
            pass
