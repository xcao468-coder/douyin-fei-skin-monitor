"""Live FLV frame source for Douyin rooms.

One ffmpeg process per room decodes the stream and emits 1 fps BGR frames on
stdout.  A reader thread keeps only the newest frame, so a slow detector never
processes stale frames (important during loading screens).

The page is re-fetched on every reconnect because the CDN URL is tied to a
short-lived signature.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import subprocess
import threading
import time
from typing import Optional

import numpy as np
import requests
from imageio_ffmpeg import get_ffmpeg_exe

from .douyin import RoomInfo, fetch_room


@dataclass
class Frame:
    index: int
    image: np.ndarray
    room: RoomInfo
    timestamp: float


class LiveStream:
    """A reconnecting 1 fps frame source.

    ``open()`` may be called repeatedly; each call re-fetches the room page and
    starts a fresh ffmpeg process.  ``read()`` returns the newest frame and
    drops any older ones that accumulated while the detector was busy.
    """

    def __init__(
        self,
        web_rid: str,
        width: int = 1280,
        height: int = 720,
        quality: str = "HD1",
        session: Optional[requests.Session] = None,
        keyframe_only: bool = False,
        max_frames: Optional[int] = None,
    ):
        self.web_rid = web_rid
        self.width = width
        self.height = height
        self.quality = quality
        self.session = session
        self.keyframe_only = keyframe_only
        self.max_frames = max_frames
        self.room: Optional[RoomInfo] = None
        self.last_error = ""
        self._proc: Optional[subprocess.Popen] = None
        self._reader: Optional[threading.Thread] = None
        self._err_reader: Optional[threading.Thread] = None
        self._stderr_tail: deque[str] = deque(maxlen=12)
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._seq = 0
        self._last_seq = 0
        self._latest: Optional[np.ndarray] = None
        self._eof = True

    # ------------------------------------------------------------------ open
    def open(self) -> bool:
        self.close()
        info = fetch_room(self.web_rid, self.session)
        self.room = info
        if not info.live:
            self.last_error = info.error or "room is not live"
            return False
        url = info.best_flv(self.quality)
        if not url:
            self.last_error = "no FLV URL"
            return False

        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._seq = 0
        self._last_seq = 0
        self._latest = None
        self._eof = False
        self._stderr_tail.clear()

        frame_bytes = self.width * self.height * 3
        cmd = [
            get_ffmpeg_exe(),
            "-hide_banner",
            "-loglevel", "error",
            "-rw_timeout", "15000000",
            "-threads", "2",
        ]
        if self.keyframe_only:
            cmd += ["-skip_frame", "nokey"]
        cmd += [
            "-i", url,
            "-an",
            "-vf", f"fps=1,scale={self.width}:{self.height}",
            "-pix_fmt", "bgr24",
        ]
        if self.max_frames:
            cmd += ["-frames:v", str(self.max_frames)]
        cmd += ["-f", "rawvideo", "-"]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=frame_bytes,
            )
        except Exception as e:
            self.last_error = f"ffmpeg start failed: {e}"
            return False
        self._proc = proc
        stop = self._stop
        cond = self._cond
        self._reader = threading.Thread(
            target=self._read_loop,
            args=(proc, stop, cond),
            name=f"read-{self.web_rid}",
            daemon=True,
        )
        self._err_reader = threading.Thread(
            target=self._err_loop, args=(proc,), name=f"err-{self.web_rid}", daemon=True
        )
        self._reader.start()
        self._err_reader.start()
        self.last_error = ""
        return True

    # ------------------------------------------------------------------ read
    def read(self, timeout: float = 10.0) -> Optional[Frame]:
        """Return the newest decoded frame, or None on EOF/timeout."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._seq <= self._last_seq and not self._eof:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
            if self._seq <= self._last_seq or self._latest is None:
                return None
            self._last_seq = self._seq
            image = self._latest
            seq = self._seq
        return Frame(index=seq, image=image, room=self.room, timestamp=time.time())

    @property
    def alive(self) -> bool:
        proc = self._proc
        return proc is not None and proc.poll() is None and not self._eof

    def error_tail(self) -> str:
        return " | ".join(self._stderr_tail)

    # ----------------------------------------------------------------- close
    def close(self) -> None:
        self._stop.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        with self._cond:
            self._eof = True
            self._latest = None
            self._cond.notify_all()
        current = threading.current_thread()
        for t in (self._reader, self._err_reader):
            if t is not None and t.is_alive() and t is not current:
                t.join(timeout=2)
        self._proc = None
        self._reader = None
        self._err_reader = None

    # --------------------------------------------------------------- workers
    def _read_loop(
        self,
        proc: subprocess.Popen,
        stop: threading.Event,
        cond: threading.Condition,
    ) -> None:
        frame_bytes = self.width * self.height * 3
        try:
            while not stop.is_set():
                if self._cond is not cond:
                    break
                buf = proc.stdout.read(frame_bytes) if proc.stdout else b""
                if len(buf) < frame_bytes:
                    break
                image = np.frombuffer(buf, np.uint8).reshape(
                    self.height, self.width, 3
                )
                with cond:
                    if self._cond is not cond:
                        break
                    self._latest = image
                    self._seq += 1
                    cond.notify_all()
        finally:
            with cond:
                if self._cond is cond:
                    self._eof = True
                    cond.notify_all()

    def _err_loop(self, proc: subprocess.Popen) -> None:
        if proc.stderr is None:
            return
        for raw in proc.stderr:
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                self._stderr_tail.append(line)
