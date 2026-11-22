"""Demo data and recording replay. Both feed the MFD's own store directly:
nothing is sent to the bridge, SimHub or the game, so neither can move the rig."""
import json
import math
import threading
import time


def demo_posts(t, dt):
    """Posts for demo time t (a 40 s loop), called every dt seconds."""
    t = t % 40.0
    posts = []

    def edge(at):
        return at <= t < at + dt

    if edge(0.0):
        posts.append({"ev": 10, "m": [38], "v": [1]})
        posts.append({"ev": 1, "m": [30], "v": ["ORIG_300i"]})
    if t < 32.0:
        gear = 1.0 if t < 5 else (0.5 if t < 8 else (0.0 if t < 27 else (0.5 if t < 30 else 1.0)))
        speed = 0.0 if t < 5 else min(220.0, (t - 5) * 14.0) if t < 24 else max(0.0, 220.0 - (t - 24) * 40.0)
        vtol = 1.0 if t < 6 else max(0.0, 1.0 - (t - 6) / 3.0) if t < 26 else min(1.0, (t - 26) / 3.0)
        acc = [0.4 * math.sin(t), 2.0 + 14.0 * max(0.0, math.sin(t / 3.0)), 9.81 if speed < 1 else 1.5]
        posts.append({"ev": 3, "m": [92, 4, 42, 9, 40, 39, 43],
                      "v": [gear, 1, vtol, [3.0 * math.sin(t), speed, 0.0], acc, [0.0, 0.3 if t < 12 else 0.0, 0.0], 2]})
        posts.append({"ev": 4, "m": [41, 53], "v": [1.0 if 15 <= t < 18 else 0.0, 0.6 if 24 <= t < 26 else 0.0]})
        if edge(20.0):
            posts.append({"ev": 9, "m": [38], "v": [1]})
        if edge(23.0):
            posts.append({"ev": 9, "m": [38], "v": [0]})
        if 24 <= t < 27 and int(t * 4) != int((t - dt) * 4):
            side = (0.6, 2.3, 3.14, -2.75)[int(t * 4) % 4]      # front, right, rear, left (observed bearings)
            posts.append({"ev": 7, "m": [40, 39, 42, 43], "v": [0.00405, 0.004 * (t - 23), side, 0.1]})
        if 12 <= t < 14 and int(t * 8) != int((t - dt) * 8):
            posts.append({"ev": 5, "m": [104, 171], "v": [0.0306, 1]})
        if edge(14.5):
            posts.append({"ev": 5, "m": [104, 171], "v": [1.0, 2]})
        if edge(16.0):
            posts.append({"ev": 6, "m": [104, 171], "v": [2, 0]})
    else:
        if edge(32.0):
            posts.append({"ev": 2, "m": [], "v": []})
            posts.append({"ev": 10, "m": [38], "v": [0]})
        posts.append({"ev": 12, "m": [45, 9, 47], "v": [1 if 35 <= t < 37 else 0, [0.0, 1.4 + math.sin(t), 0.0], 80.0]})
    if int(t) != int(t - dt):
        posts.append({"ev": 14, "m": [38], "v": [72.0 + 30.0 * abs(math.sin(t / 6.0))]})
    return posts


class DemoFeeder(threading.Thread):
    def __init__(self, store, rate=30.0):
        super().__init__(daemon=True, name="mfd-demo")
        self.store, self.dt, self.running = store, 1.0 / rate, True

    def run(self):
        start = time.monotonic()
        while self.running:
            for post in demo_posts(time.monotonic() - start, self.dt):
                self.store.feed(post)
            time.sleep(self.dt)


def read_recording(path):
    """Yields (time, post) from a probe/watch .ndjson recording (marks skipped)."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                post = json.loads(line)
            except ValueError:
                continue
            if not isinstance(post, dict) or not isinstance(post.get("ev"), int):
                continue
            stamp = post.get("rx", post.get("t"))
            yield (float(stamp) if isinstance(stamp, (int, float)) else None), post


class ReplayFeeder(threading.Thread):
    def __init__(self, store, path, speed=1.0, loop=True):
        super().__init__(daemon=True, name="mfd-replay")
        self.store, self.path, self.speed, self.loop, self.running = store, path, max(0.05, speed), loop, True

    def run(self):
        while self.running:
            first = wall = None
            fed = 0
            for stamp, post in read_recording(self.path):
                if not self.running:
                    return
                if stamp is not None:
                    if first is None:
                        first, wall = stamp, time.monotonic()
                    wait = (stamp - first) / self.speed - (time.monotonic() - wall)
                    if wait > 0:
                        time.sleep(min(wait, 5.0))
                try:
                    self.store.feed(post)
                except Exception:  # noqa: BLE001  one bad post in a recording must not end the replay (N5)
                    self.store.bad += 1
                    continue
                fed += 1
            if not self.loop:
                return
            if not fed:
                time.sleep(1.0)     # nothing usable in the file: do not spin
