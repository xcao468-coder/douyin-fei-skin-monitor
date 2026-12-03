"""Per-room live monitor state machine.

Normal mode samples the stream at 1 fps.  After a confirmed skin hit the
stream is closed immediately and the room enters a low-rate cooldown: one
frame every ``recheck_seconds`` (default 50 s) is enough to notice that the
match has ended.  When the game is over (the frame is no longer the green
in-game map) the worker reconnects at 1 fps for the next loading screen.

Detection itself is guarded by a shared semaphore so that ten rooms reaching
a loading screen at the same time do not start ten SIFT bursts at once.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import random
import re
import threading
import time
import traceback
from typing import Callable, Optional

import requests

from .alerts import save_alert
from .douyin import load_cookies
from .io_utils import imwrite
from .phase import PhaseDetector
from .pipeline import Hit, LoadingSkinDetector
from .stream import Frame, LiveStream

WEB_RID_RE = re.compile(r"live\.douyin\.com/(\d+)")
RAW_RID_RE = re.compile(r"^(\d{6,})$")


def card_position(index: int) -> str:
    row = "上" if index < 5 else "下"
    return f"{row}排第{index % 5 + 1}张"


def parse_web_rid(text: str) -> str:
    text = text.strip()
    m = WEB_RID_RE.search(text)
    if m:
        return m.group(1)
    m = RAW_RID_RE.match(text)
    if m:
        return m.group(1)
    raise ValueError(f"not a Douyin live URL or web_rid: {text!r}")


@dataclass
class RoomSpec:
    name: str
    url: str
    enabled: bool = True

    @property
    def web_rid(self) -> str:
        return parse_web_rid(self.url)


HitCallback = Callable[["RoomMonitor", Frame, Hit, str], None]


class RoomMonitor(threading.Thread):
    def __init__(
        self,
        spec: RoomSpec,
        detector_factory: Callable[[], LoadingSkinDetector],
        on_hit: HitCallback,
        stop_event: threading.Event,
        *,
        alert_dir: str,
        detect_sem: Optional[threading.Semaphore] = None,
        quality: str = "HD1",
        width: int = 1280,
        height: int = 720,
        retry_seconds: float = 5.0,
        ended_retry_seconds: float = 300.0,
        recheck_seconds: float = 50.0,
        probe_quality: str = "SD1",
        probe_width: int = 1280,
        probe_height: int = 720,
        save_gate_dir: Optional[str] = None,
        cookie_path: Optional[str] = None,
        verbose: bool = False,
        log_sink: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[["RoomMonitor", str], None]] = None,
    ):
        super().__init__(name=f"room-{spec.name}", daemon=True)
        self.spec = spec
        self.detector_factory = detector_factory
        self.on_hit = on_hit
        self.stop_event = stop_event
        self.alert_dir = alert_dir
        self.detect_sem = detect_sem
        self.quality = quality
        self.width = width
        self.height = height
        self.retry_seconds = retry_seconds
        self.ended_retry_seconds = ended_retry_seconds
        self.recheck_seconds = recheck_seconds
        self.probe_quality = probe_quality
        self.probe_width = probe_width
        self.probe_height = probe_height
        self.save_gate_dir = save_gate_dir
        self.verbose = verbose
        self.log_sink = log_sink
        self.on_status = on_status

        self.session = requests.Session()
        if cookie_path:
            loaded = load_cookies(cookie_path, self.session)
            if loaded:
                self._log(f"loaded {loaded} Douyin cookies")
        self.stream: Optional[LiveStream] = None
        self.detector: Optional[LoadingSkinDetector] = None
        self.status = "starting"
        self.last_hit: dict = {}
        self.game_rect: Optional[tuple[float, float, float, float]] = None
        self.last_phase: dict = {}
        self.phase = PhaseDetector()
        self._status_lock = threading.Lock()
        self._failures = 0

    # ---------------------------------------------------------------- public
    def request_stop(self) -> None:
        self.stop_event.set()
        stream = self.stream
        if stream is not None:
            stream.close()

    def snapshot(self) -> dict:
        last = self.detector.last if self.detector is not None else {}
        return {
            "name": self.spec.name,
            "url": self.spec.url,
            "enabled": self.spec.enabled,
            "state": self.status,
            "gate_score": last.get("gate_score"),
            "best": last.get("best"),
            "inliers": last.get("inliers"),
            "last_hit": self.last_hit or None,
            "phase": self.last_phase or None,
        }

    def status_line(self) -> str:
        last = self.detector.last if self.detector is not None else {}
        score = last.get("gate_score")
        score_text = f"{score:.1f}" if isinstance(score, (int, float)) else "-"
        best = last.get("best") or "-"
        inliers = last.get("inliers")
        return (
            f"{self.status:<10} gate={score_text:>5} best={best} "
            f"inl={inliers if inliers is not None else '-'}"
        )

    # ----------------------------------------------------------------- thread
    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                self._watch()
            except Exception as exc:
                self._set_status(f"error: {type(exc).__name__}")
                self._log(f"worker error: {exc}")
                if self.verbose:
                    traceback.print_exc()
                self.stop_event.wait(self.retry_seconds)
        self._set_status("stopped")
        try:
            self.session.close()
        except Exception:
            pass

    # ----------------------------------------------------------------- states
    def _backoff_seconds(self) -> float:
        return min(300.0, self.retry_seconds * (2 ** min(self._failures, 4)))

    def _watch(self) -> None:
        stream = LiveStream(
            self.spec.web_rid,
            width=self.width,
            height=self.height,
            quality=self.quality,
            session=self.session,
        )
        self.stream = stream
        try:
            if not stream.open():
                self._set_status(f"offline: {stream.last_error}")
                if "room ended" in stream.last_error:
                    wait = self.ended_retry_seconds
                else:
                    self._failures += 1
                    wait = self._backoff_seconds()
                    if self._failures > 1:
                        self._log(
                            f"reconnect backoff {wait:.0f}s "
                            f"(failures={self._failures})"
                        )
                self.stop_event.wait(wait)
                return

            self.detector = self.detector_factory()
            self._set_status("watching")
            gate_logged = False
            gate_streak = 0
            frames_seen = 0

            while not self.stop_event.is_set():
                frame = stream.read(timeout=10.0)
                if frame is None:
                    if not self.stop_event.is_set():
                        self._set_status("stream lost")
                        if frames_seen < 60:
                            self._failures += 1
                        else:
                            self._failures = 0
                        wait = self._backoff_seconds()
                        self._log(f"stream lost, retry in {wait:.0f}s")
                        self.stop_event.wait(wait)
                    return
                frames_seen += 1
                if frames_seen >= 60:
                    self._failures = 0

                sig = self.phase.signals(frame.image, self.game_rect)
                if sig["in_game"]:
                    self.last_phase = {
                        "green": round(sig["green"], 3),
                        "bag_left": round(sig["bag_left"].score, 3),
                        "bag_right": round(sig["bag_right"].score, 3),
                        "hud": round(sig["hud"].score, 3),
                        "in_game": True,
                    }
                    self._log(
                        "in game on connect (green=%.3f bagL=%.2f bagR=%.2f "
                        "hud=%.2f), skip 1 fps -> cooldown"
                        % (
                            sig["green"],
                            sig["bag_left"].score,
                            sig["bag_right"].score,
                            sig["hud"].score,
                        )
                    )
                    self._cooldown()
                    return

                hit = self._detect(frame.image)
                last = self.detector.last if self.detector is not None else {}
                if last.get("gate") and last.get("game_rect"):
                    self.game_rect = last["game_rect"]
                gate_streak = gate_streak + 1 if last.get("gate") else 0

                if last.get("gate"):
                    if not gate_logged:
                        self._log(
                            "loading grid: score=%.1f best=%s inl=%s"
                            % (
                                last.get("gate_score", 0.0),
                                last.get("best"),
                                last.get("inliers"),
                            )
                        )
                        gate_logged = True
                        if self.save_gate_dir:
                            try:
                                os.makedirs(self.save_gate_dir, exist_ok=True)
                                name = (
                                    time.strftime("%Y%m%d_%H%M%S")
                                    + f"_{self.spec.web_rid}"
                                    + f"_gate{float(last.get('gate_score', 0)):.0f}.jpg"
                                )
                                imwrite(
                                    os.path.join(self.save_gate_dir, name),
                                    frame.image,
                                    quality=90,
                                )
                            except Exception as exc:
                                if self.verbose:
                                    self._log(f"save gate failed: {exc}")
                else:
                    gate_logged = False

                if hit is not None:
                    self._handle_hit(frame, hit)
                    self._cooldown()
                    return

                if gate_streak >= 3:
                    self._log(
                        "loading screen without 暃 (gate=%.1f best=%s inl=%s), "
                        "enter cooldown"
                        % (
                            last.get("gate_score", 0.0),
                            last.get("best"),
                            last.get("inliers"),
                        )
                    )
                    self._cooldown()
                    return
        finally:
            stream.close()
            self.stream = None

    def _cooldown(self) -> None:
        """Low-rate checks until the current match is over."""
        self._set_status("cooldown")
        if self.detector is not None:
            # Do not keep showing the low-confidence loading candidate in the UI.
            self.detector.last = {}
        checks = 0
        low_streak = 0
        while not self.stop_event.is_set():
            # Small jitter spreads ten rooms' probes instead of starting ten
            # ffmpeg processes on the same second.
            jitter = min(5.0, self.recheck_seconds * 0.1)
            if self.stop_event.wait(
                self.recheck_seconds + random.uniform(0.0, jitter)
            ):
                return
            checks += 1

            stream = LiveStream(
                self.spec.web_rid,
                width=self.probe_width,
                height=self.probe_height,
                quality=self.probe_quality,
                session=self.session,
                keyframe_only=True,
                max_frames=1,
            )
            self.stream = stream
            try:
                if not stream.open():
                    if self.verbose:
                        self._log(f"cooldown: offline ({stream.last_error})")
                    continue
                frame = stream.read(timeout=12.0)
                if frame is None:
                    if self.verbose:
                        self._log(f"cooldown: no frame ({stream.error_tail()})")
                    continue

                sig = self.phase.signals(frame.image, self.game_rect)
                self.last_phase = {
                    "green": round(sig["green"], 3),
                    "bag_left": round(sig["bag_left"].score, 3),
                    "bag_right": round(sig["bag_right"].score, 3),
                    "hud": round(sig["hud"].score, 3),
                    "in_game": bool(sig["in_game"]),
                }
                if sig["in_game"]:
                    low_streak = 0
                    if self.verbose or checks % 6 == 0:
                        self._log(
                            "cooldown: in game (green=%.3f bagL=%.2f bagR=%.2f hud=%.2f)"
                            % (
                                sig["green"],
                                sig["bag_left"].score,
                                sig["bag_right"].score,
                                sig["hud"].score,
                            )
                        )
                else:
                    low_streak += 1
                    if low_streak < 2:
                        self._log(
                            "cooldown: all signals false (1/2), wait one more probe"
                        )
                        continue
                    self._log(
                        "cooldown: game over after 2 confirmations "
                        "(green=%.3f bagL=%.2f bagR=%.2f hud=%.2f), resume"
                        % (
                            sig["green"],
                            sig["bag_left"].score,
                            sig["bag_right"].score,
                            sig["hud"].score,
                        )
                    )
                    return
            finally:
                stream.close()
                if self.stream is stream:
                    self.stream = None

    # --------------------------------------------------------------- helpers
    def _detect(self, image) -> Optional[Hit]:
        assert self.detector is not None
        if self.detect_sem is None:
            return self.detector.process(image)
        with self.detect_sem:
            return self.detector.process(image)

    def _handle_hit(self, frame: Frame, hit: Hit) -> None:
        # Stop decoding before doing snapshot/notification work.
        self._failures = 0
        stream = self.stream
        if stream is not None:
            stream.close()

        snapshot = ""
        try:
            snapshot = save_alert(
                frame.image, self.spec.name, hit, self.alert_dir
            )
        except Exception as exc:
            self._log(f"snapshot failed: {exc}")

        self.last_hit = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "skin": hit.skin,
            "label_cn": hit.label_cn,
            "card": hit.card_index + 1,
            "position": card_position(hit.card_index),
            "inliers": hit.inliers,
            "snapshot": snapshot,
        }
        self._log(
            f"HIT {hit.label_cn} {card_position(hit.card_index)} "
            f"inliers={hit.inliers} -> {snapshot or 'no snapshot'}"
        )
        try:
            os.makedirs(self.alert_dir, exist_ok=True)
            record = {
                "room": self.spec.name,
                "url": self.spec.url,
                **self.last_hit,
            }
            with open(
                os.path.join(self.alert_dir, "hits.jsonl"), "a", encoding="utf-8"
            ) as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as exc:
            if self.verbose:
                self._log(f"write hits.jsonl failed: {exc}")
        try:
            self.on_hit(self, frame, hit, snapshot)
        except Exception as exc:
            self._log(f"alert callback failed: {exc}")
            if self.verbose:
                traceback.print_exc()

    def _set_status(self, status: str) -> None:
        changed = False
        with self._status_lock:
            if status != self.status:
                self.status = status
                changed = True
        if changed:
            self._log(status)
            if self.on_status is not None:
                try:
                    self.on_status(self, status)
                except Exception as exc:
                    self._log(f"status callback failed: {exc}")

    def _log(self, message: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {self.spec.name}: {message}"
        if self.log_sink is not None:
            self.log_sink(line)
        else:
            print(line, flush=True)
