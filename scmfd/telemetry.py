"""Telemetry store + local UDP listener.

Posts are the bridge's JSON lines: {"t","ev","name","m":[ids],"v":[values]} (contract section 1).
The listener binds 127.0.0.1 only and never sends anything. A bad post is counted and dropped; it
can never stop the listener.
"""
import json
import socket
import sys
import threading
import time

from . import catalog as cat

LOCAL_ADDR = "127.0.0.1"
MAX_LINE = 16384           # longer lines are not telemetry


class Store:
    """Latest value of every catalog item. Thread-safe."""

    def __init__(self, catalog, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.posts = 0
        self.bad = 0
        self.synthetic = 0
        self.last_rx = None
        self.set_catalog(catalog)

    def set_catalog(self, catalog):
        with self.lock:
            self.catalog = catalog
            self.items = cat.by_key(catalog)
            self.index = {}
            for item in catalog["items"]:
                self.index.setdefault(item["ev"], []).append(item)
            self.resets = {}
            for rule in catalog.get("resets", []):
                try:
                    self.resets.setdefault(int(rule["on_ev"]), set()).update(int(e) for e in rule.get("clear_ev", []))
                except (KeyError, TypeError, ValueError):
                    continue
            self.skip_names = set(catalog.get("synthetic") or ("sc_start_selftest",))
            self.values = {}    # key -> value
            self.stamp = {}     # key -> time of last post
            self.shown = {}     # key -> state shown (debounce)
            self.pending = {}   # key -> (state, since)

    def feed_line(self, data):
        try:
            if isinstance(data, bytes):
                if len(data) > MAX_LINE:
                    raise ValueError("line too long")
                data = data.decode("utf-8", "replace")
            post = json.loads(data)
        except (ValueError, RecursionError):
            self.bad += 1
            return False
        return self.feed(post)

    def feed(self, post):
        if not isinstance(post, dict) or not isinstance(post.get("ev"), int) or isinstance(post.get("ev"), bool):
            self.bad += 1
            return False
        ids, vals = post.get("m", []), post.get("v", [])
        if not isinstance(ids, list) or not isinstance(vals, list):
            self.bad += 1
            return False
        name = post.get("name")
        if isinstance(name, str) and name in self.skip_names:     # a list as name raised TypeError (N5 in 0.4.8)
            self.synthetic += 1
            return False
        ev = post["ev"]
        now = self.clock()
        with self.lock:
            self.posts += 1
            self.last_rx = now
            for clear_ev in self.resets.get(ev, ()):
                for item in self.index.get(clear_ev, []):
                    if item["kind"] != "counter":
                        self.values.pop(item["key"], None)
                        self.stamp.pop(item["key"], None)
            for item in self.index.get(ev, []):
                fid = item.get("id")
                if fid is None:
                    raw = 1
                else:
                    try:
                        raw = vals[ids.index(fid)]
                    except (ValueError, IndexError):
                        continue
                key = item["key"]
                kind = item["kind"]
                if kind in ("counter", "pulse"):
                    if not cat.match_when(item, raw):
                        continue
                    self.values[key] = self.values.get(key, 0) + 1 if kind == "counter" else 1
                    self.stamp[key] = now
                    continue
                val = cat.transform(item, raw)
                if val is None:
                    continue
                self.values[key] = val
                self.stamp[key] = now
        return True

    def reset_counters(self):
        with self.lock:
            for item in self.catalog["items"]:
                if item["kind"] == "counter":
                    self.values.pop(item["key"], None)

    def age(self, key):
        """Seconds since the item's last post, or None."""
        with self.lock:
            stamp = self.stamp.get(key)
            return None if stamp is None else self.clock() - stamp

    def read(self, key):
        """-> (value, state). value None = no data."""
        item = self.items.get(key)
        if item is None:
            return None, cat.NODATA
        now = self.clock()
        with self.lock:
            val = self.values.get(key)
            stamp = self.stamp.get(key)
            kind = item["kind"]
            if kind == "counter":
                return (val or 0), "value"
            if kind == "pulse":
                on = stamp is not None and (now - stamp) * 1000.0 <= float(item.get("hold_ms", 500))
                return (1 if on else 0), ("on" if on else "off")
            stale = item.get("stale_s")
            if val is not None and stale and stamp is not None and now - stamp > float(stale):
                val = None
            if kind != "state":
                return val, ("value" if val is not None else cat.NODATA)
            state = cat.state_of(item, val)
            deb = float(item.get("debounce_ms", 0)) / 1000.0
            if deb > 0:
                shown = self.shown.get(key)
                if shown is None:
                    self.shown[key] = state
                elif state != shown:
                    pend = self.pending.get(key)
                    if pend is None or pend[0] != state:
                        self.pending[key] = (state, now)
                        state = shown
                    elif now - pend[1] >= deb:
                        self.shown[key] = state
                        self.pending.pop(key, None)
                    else:
                        state = shown
                else:
                    self.pending.pop(key, None)
            return val, state

    def link_age(self):
        with self.lock:
            return None if self.last_rx is None else self.clock() - self.last_rx


class Listener(threading.Thread):
    """Receives posts on 127.0.0.1:port and feeds the store. Receive only."""

    def __init__(self, store, port):
        super().__init__(daemon=True, name="mfd-telemetry")
        self.store = store
        self.port = int(port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((LOCAL_ADDR, self.port))
        self.sock.settimeout(0.25)
        self.running = True
        self.errors = 0
        self.socket_errors = 0

    def run(self):
        while self.running:
            try:
                data, _addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError as exc:
                # bug fix B4: one socket error (e.g. Windows WSAECONNRESET 10054) used to end the listener
                # silently and the MFD showed NO DATA until restarted. Stop only when the MFD stops it.
                if not self.running:
                    break
                self.errors += 1
                self.socket_errors += 1
                if self.socket_errors <= 3:
                    print("MFD: telemetry receive error (%s: %s); still listening" % (type(exc).__name__, exc),
                          file=sys.stderr)
                time.sleep(0.1)
                continue
            for line in data.splitlines():
                if not line.strip():
                    continue
                try:
                    self.store.feed_line(line)
                except Exception as exc:  # noqa: BLE001  a bad post must never stop the listener
                    self.store.bad += 1
                    self.errors += 1
                    if self.errors <= 3:
                        print("MFD: post dropped (%s: %s)" % (type(exc).__name__, exc), file=sys.stderr)

    def stop(self):
        """Stop and let go of the port before returning (the port is bound again right away when
        the MFD restarts with new settings; a receive still waiting would keep it busy)."""
        self.running = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)        # wakes a waiting recvfrom
        except OSError:
            pass
        if self.is_alive() and self is not threading.current_thread():
            self.join(timeout=2.0)
        try:
            self.sock.close()
        except OSError:
            pass
