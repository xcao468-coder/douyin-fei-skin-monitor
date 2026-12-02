"""State-machine test with a fake live stream (no network / ffmpeg)."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.io_utils import imread  # noqa: E402
from src.monitor import RoomMonitor, RoomSpec  # noqa: E402
from src.pipeline import LoadingSkinDetector  # noqa: E402
from src.stream import Frame  # noqa: E402


class FakeStream:
    scripts: list[list] = []
    instances: list["FakeStream"] = []

    def __init__(self, *args, **kwargs):
        self.frames = list(self.scripts.pop(0)) if self.scripts else []
        self.closed = False
        self.last_error = "fake"
        FakeStream.instances.append(self)

    def open(self):
        return True

    def read(self, timeout=10.0):
        if not self.frames or self.closed:
            return None
        return Frame(index=0, image=self.frames.pop(0), room=None, timestamp=0.0)

    def close(self):
        self.closed = True

    def error_tail(self):
        return "fake"


def main():
    import src.monitor as monitor_mod

    loading = imread(os.path.join(ROOT, "tests", "assets", "loading_bipo.jpg"))
    gameplay = imread(os.path.join(ROOT, "tests", "assets", "gameplay.jpg"))
    assert loading is not None and gameplay is not None

    # watch #1 (2 loading frames -> hit), cooldown #1 (gameplay -> stay),
    # cooldown #2 (loading -> resume), watch #2 (2 loading frames -> hit).
    FakeStream.scripts = [
        [loading, loading],
        [gameplay],
        [loading],
        [loading],
        [loading, loading],
    ]
    FakeStream.instances = []
    monitor_mod.LiveStream = FakeStream

    stop = threading.Event()
    hits = []
    tmp = tempfile.mkdtemp(prefix="fei_monitor_test_")

    def on_hit(worker, frame, hit, snapshot):
        hits.append((hit.skin, hit.card_index, snapshot))
        if len(hits) >= 2:
            stop.set()

    worker = RoomMonitor(
        RoomSpec(name="小国暃", url="https://live.douyin.com/123456789"),
        lambda: LoadingSkinDetector(os.path.join(ROOT, "data", "skins")),
        on_hit,
        stop,
        alert_dir=tmp,
        recheck_seconds=0.05,
        retry_seconds=0.05,
    )
    worker.start()
    worker.join(timeout=30)
    assert not worker.is_alive(), "worker did not stop"
    assert len(hits) == 2, hits
    assert all(h[0] == "bipo_feiyin" for h in hits), hits
    assert all(h[1] == 6 for h in hits), hits  # bottom row, second card (0-based)
    for _, _, snapshot in hits:
        assert snapshot and os.path.exists(snapshot), snapshot
        assert "小国暃" in os.path.basename(snapshot), snapshot
    assert len(FakeStream.instances) == 5, len(FakeStream.instances)
    print("PASS", hits)

    # A 5x2 loading screen without 暃 must still enter cooldown, without an alert.
    no_fei = imread(os.path.join(ROOT, "tests", "assets", "loading_no_fei.jpg"))
    assert no_fei is not None
    FakeStream.scripts = [
        [no_fei, no_fei, no_fei],
        [gameplay],
    ]
    FakeStream.instances = []
    stop2 = threading.Event()
    hits2 = []

    def on_hit2(worker, frame, hit, snapshot):
        hits2.append(hit.skin)

    worker2 = RoomMonitor(
        RoomSpec(name="小国暃", url="https://live.douyin.com/123456789"),
        lambda: LoadingSkinDetector(os.path.join(ROOT, "data", "skins")),
        on_hit2,
        stop2,
        alert_dir=tmp,
        recheck_seconds=0.10,
        retry_seconds=0.05,
    )
    worker2.start()
    deadline = time.time() + 15
    while time.time() < deadline and not (
        worker2.status == "cooldown" and worker2.last_phase.get("in_game")
    ):
        time.sleep(0.1)
    assert worker2.status == "cooldown", worker2.status
    assert not hits2, hits2
    assert worker2.last_phase.get("in_game") is True, worker2.last_phase
    stop2.set()
    worker2.request_stop()
    worker2.join(timeout=10)
    assert not worker2.is_alive()
    print("PASS no-fei loading -> cooldown", worker2.last_phase)

    # If the monitor connects mid-game, phase-first must enter cooldown immediately.
    FakeStream.scripts = [[gameplay], [gameplay]]
    FakeStream.instances = []
    stop3 = threading.Event()
    hits3 = []

    def on_hit3(worker, frame, hit, snapshot):
        hits3.append(hit.skin)

    worker3 = RoomMonitor(
        RoomSpec(name="小国暃", url="https://live.douyin.com/123456789"),
        lambda: LoadingSkinDetector(os.path.join(ROOT, "data", "skins")),
        on_hit3,
        stop3,
        alert_dir=tmp,
        recheck_seconds=0.10,
        retry_seconds=0.05,
    )
    worker3.start()
    deadline = time.time() + 10
    while time.time() < deadline and not (
        worker3.status == "cooldown" and worker3.last_phase.get("in_game")
    ):
        time.sleep(0.1)
    assert worker3.status == "cooldown", worker3.status
    assert worker3.last_phase.get("in_game") is True, worker3.last_phase
    assert not hits3, hits3
    stop3.set()
    worker3.request_stop()
    worker3.join(timeout=10)
    assert not worker3.is_alive()
    print("PASS in-game on connect -> cooldown", worker3.last_phase)
    print("tmp", tmp)


if __name__ == "__main__":
    main()
