"""Button actions: keyboard shortcuts and macros only (nothing else reaches the game).

Action text (steps separated by ';'):
    N                    tap a key
    RALT+N               key combination (modifiers first)
    hold 800 F           hold a key or combination for 800 ms
    mirror F             key down while the button is held, up when it is let go
                         (one step on its own; for "hold to ..." bindings)
    wait 250             pause
    page COMBAT          switch this surface to another page
    view RAW             switch the central display to another view
    tray left            open the page's left tray (its buttons cover the display); again = close.
                         tray right likewise; tray close closes any open tray
    reset                reset all counters
    quit                 close the MFD (for full-screen touch windows)
Example:  LALT+K; wait 200; page COMBAT
"""
import collections
import queue
import sys
import threading
import time

# name: (evdev key name, Windows scan code, extended flag)
KEYS = {
    "ESC": ("KEY_ESC", 0x01, 0), "MINUS": ("KEY_MINUS", 0x0C, 0), "EQUAL": ("KEY_EQUAL", 0x0D, 0),
    "BACKSPACE": ("KEY_BACKSPACE", 0x0E, 0), "TAB": ("KEY_TAB", 0x0F, 0),
    "LBRACKET": ("KEY_LEFTBRACE", 0x1A, 0), "RBRACKET": ("KEY_RIGHTBRACE", 0x1B, 0),
    "ENTER": ("KEY_ENTER", 0x1C, 0), "LCTRL": ("KEY_LEFTCTRL", 0x1D, 0),
    "SEMICOLON": ("KEY_SEMICOLON", 0x27, 0), "APOSTROPHE": ("KEY_APOSTROPHE", 0x28, 0),
    "GRAVE": ("KEY_GRAVE", 0x29, 0), "LSHIFT": ("KEY_LEFTSHIFT", 0x2A, 0),
    "BACKSLASH": ("KEY_BACKSLASH", 0x2B, 0), "COMMA": ("KEY_COMMA", 0x33, 0),
    "PERIOD": ("KEY_DOT", 0x34, 0), "SLASH": ("KEY_SLASH", 0x35, 0), "RSHIFT": ("KEY_RIGHTSHIFT", 0x36, 0),
    "KPASTERISK": ("KEY_KPASTERISK", 0x37, 0), "LALT": ("KEY_LEFTALT", 0x38, 0),
    "SPACE": ("KEY_SPACE", 0x39, 0), "CAPSLOCK": ("KEY_CAPSLOCK", 0x3A, 0),
    "NUMLOCK": ("KEY_NUMLOCK", 0x45, 1), "SCROLLLOCK": ("KEY_SCROLLLOCK", 0x46, 0),
    "KP7": ("KEY_KP7", 0x47, 0), "KP8": ("KEY_KP8", 0x48, 0), "KP9": ("KEY_KP9", 0x49, 0),
    "KPMINUS": ("KEY_KPMINUS", 0x4A, 0), "KP4": ("KEY_KP4", 0x4B, 0), "KP5": ("KEY_KP5", 0x4C, 0),
    "KP6": ("KEY_KP6", 0x4D, 0), "KPPLUS": ("KEY_KPPLUS", 0x4E, 0), "KP1": ("KEY_KP1", 0x4F, 0),
    "KP2": ("KEY_KP2", 0x50, 0), "KP3": ("KEY_KP3", 0x51, 0), "KP0": ("KEY_KP0", 0x52, 0),
    "KPDOT": ("KEY_KPDOT", 0x53, 0), "F11": ("KEY_F11", 0x57, 0), "F12": ("KEY_F12", 0x58, 0),
    "RCTRL": ("KEY_RIGHTCTRL", 0x1D, 1), "RALT": ("KEY_RIGHTALT", 0x38, 1),
    "KPENTER": ("KEY_KPENTER", 0x1C, 1), "KPSLASH": ("KEY_KPSLASH", 0x35, 1),
    "HOME": ("KEY_HOME", 0x47, 1), "UP": ("KEY_UP", 0x48, 1), "PAGEUP": ("KEY_PAGEUP", 0x49, 1),
    "LEFT": ("KEY_LEFT", 0x4B, 1), "RIGHT": ("KEY_RIGHT", 0x4D, 1), "END": ("KEY_END", 0x4F, 1),
    "DOWN": ("KEY_DOWN", 0x50, 1), "PAGEDOWN": ("KEY_PAGEDOWN", 0x51, 1),
    "INSERT": ("KEY_INSERT", 0x52, 1), "DELETE": ("KEY_DELETE", 0x53, 1),
}
for _i, _c in enumerate("1234567890"):
    KEYS[_c] = ("KEY_" + _c, 0x02 + _i, 0)
for _row, _base in (("QWERTYUIOP", 0x10), ("ASDFGHJKL", 0x1E), ("ZXCVBNM", 0x2C)):
    for _i, _c in enumerate(_row):
        KEYS[_c] = ("KEY_" + _c, _base + _i, 0)
for _i in range(10):
    KEYS["F%d" % (_i + 1)] = ("KEY_F%d" % (_i + 1), 0x3B + _i, 0)
for _i in range(11):  # F13..F23 (handy: no keyboard has them, so they never clash)
    KEYS["F%d" % (_i + 13)] = ("KEY_F%d" % (_i + 13), 0x64 + _i, 0)
KEYS["F24"] = ("KEY_F24", 0x76, 0)
ALIASES = {"CTRL": "LCTRL", "ALT": "LALT", "SHIFT": "LSHIFT", "RETURN": "ENTER", "ESCAPE": "ESC",
           "DEL": "DELETE", "INS": "INSERT", "PGUP": "PAGEUP", "PGDN": "PAGEDOWN", "DOT": "PERIOD"}


class ActionError(ValueError):
    pass


def parse_combo(text):
    names = []
    for part in text.replace(" ", "").upper().split("+"):
        name = ALIASES.get(part, part)
        if name not in KEYS:
            raise ActionError("unknown key %r" % part)
        names.append(name)
    if not names:
        raise ActionError("empty key combination")
    return names


def parse_action(text):
    """Action text -> list of steps: ('keys', names, hold_ms|None) | ('wait', ms) | ('page', n) | ('view', n) | ('reset',) | ('quit',)."""
    steps = []
    for raw in (text or "").split(";"):
        part = raw.strip()
        if not part:
            continue
        word, _, rest = part.partition(" ")
        low = word.lower()
        rest = rest.strip()
        try:
            if low == "wait":
                steps.append(("wait", max(0, min(10000, int(rest)))))
            elif low == "mirror":
                steps.append(("mirror", parse_combo(rest)))
            elif low == "hold":
                ms, _, combo = rest.partition(" ")
                steps.append(("keys", parse_combo(combo), max(1, min(10000, int(ms)))))
            elif low in ("page", "view"):
                if not rest:
                    raise ActionError("%s needs a name" % low)
                steps.append((low, rest))
            elif low == "tray":
                if rest.lower() not in TRAYS:
                    raise ActionError("tray needs left, right or close")
                steps.append(("tray", rest.lower()))
            elif low in ("reset", "quit") and not rest:
                steps.append((low,))
            else:
                steps.append(("keys", parse_combo(part), None))
        except ValueError as exc:
            if isinstance(exc, ActionError):
                raise
            raise ActionError("bad step %r" % part)
    if any(s[0] == "mirror" for s in steps) and len(steps) != 1:
        raise ActionError("mirror must be the only step of a button")
    return steps


TRAYS = ("left", "right", "close")
INTERNAL = ("page", "view", "reset", "quit", "tray")     # steps the MFD does itself (no key press)


def tray_target(text):
    """'tray left' -> 'left' when that is the button's only step, else None."""
    try:
        steps = parse_action(text)
    except ActionError:
        return None
    return steps[0][1] if len(steps) == 1 and steps[0][0] == "tray" else None


def check_action(text):
    """'' if the text is a valid action, else the problem."""
    try:
        parse_action(text)
        return ""
    except ActionError as exc:
        return str(exc)


# ---------------------------------------------------------------- key backends

class LogBackend:
    """Sends nothing; records what would be sent (dry run and tests)."""
    name = "log"

    def __init__(self):
        self.events = []

    def key(self, name, down):
        self.events.append((name, down))

    def close(self):
        pass


class UInputBackend:
    """Linux: a virtual keyboard through /dev/uinput (same as a macro keyboard)."""
    name = "uinput"

    def __init__(self):
        import evdev
        from evdev import ecodes
        self.ecodes = ecodes
        codes = [getattr(ecodes, v[0]) for v in KEYS.values() if hasattr(ecodes, v[0])]
        self.dev = evdev.UInput({ecodes.EV_KEY: codes}, name="sc-mfd-keyboard")

    def key(self, name, down):
        code = getattr(self.ecodes, KEYS[name][0])
        self.dev.write(self.ecodes.EV_KEY, code, 1 if down else 0)
        self.dev.syn()

    def close(self):
        self.dev.close()


class WinBackend:
    """Windows: SendInput with hardware scan codes."""
    name = "sendinput"

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class MOUSEINPUT(ctypes.Structure):  # sizes the union correctly
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self.INPUT, self.KEYBDINPUT = INPUT, KEYBDINPUT
        self.send_input = ctypes.windll.user32.SendInput
        self.failed = 0

    def key(self, name, down):
        _ev, scan, ext = KEYS[name]
        flags = 0x0008 | (0 if down else 0x0002) | (0x0001 if ext else 0)  # SCANCODE | KEYUP | EXTENDEDKEY
        inp = self.INPUT(type=1)
        inp.u.ki = self.KEYBDINPUT(0, scan, flags, 0, 0)
        if self.send_input(1, self.ctypes.byref(inp), self.ctypes.sizeof(inp)) != 1:
            # 0 = blocked, e.g. the game runs as administrator and this MFD does not (UIPI)
            self.failed += 1
            raise OSError("SendInput refused the key (is the game running as administrator?)")

    def close(self):
        pass


def make_backend(name="auto"):
    """-> (backend, problem). On a problem the backend is a LogBackend (keys are not sent)."""
    name = (name or "auto").lower()
    if name in ("log", "none", "dry-run"):
        return LogBackend(), ""
    if name == "auto":
        name = "sendinput" if sys.platform.startswith("win") else "uinput"
    try:
        if name == "sendinput":
            return WinBackend(), ""
        if name == "uinput":
            return UInputBackend(), ""
        return LogBackend(), "unknown key backend %r" % name
    except Exception as exc:  # no permission on /dev/uinput, module missing, wrong platform
        return LogBackend(), "%s keyboard not available (%s: %s); key presses are NOT sent" % (
            name, type(exc).__name__, exc)


class Executor(threading.Thread):
    """Runs actions one after another off the UI thread. Every key it pressed is released again,
    also when a step fails; presses that arrive while MAX_QUEUE jobs wait are dropped.

    Keys of "mirror" buttons (held while the finger is down) do not wait in the queue (bug fix N7 in
    0.4.8: their release waited behind queued macros, so the key stayed held in the game). Their
    releases are sent at once, also during a macro's wait or hold; their presses are sent between
    macro steps and during waits, never while a macro holds a key combination (they would join it)."""
    MAX_QUEUE = 8

    def __init__(self, backend, tap_ms=60, sleep=time.sleep):
        super().__init__(daemon=True, name="mfd-actions")
        self.backend = backend
        self.tap_ms = tap_ms
        self.sleep = sleep
        self.queue = queue.Queue()
        self.busy = False
        self.down = []          # keys currently held by this executor, in press order
        self.dropped = 0
        self.lock = threading.Lock()
        self.urgent = collections.deque()   # ("down" | "up", names) of mirror buttons, in order
        self.mirror = set()                 # keys held for mirror buttons
        self.wake = threading.Event()

    def submit(self, steps, on_internal):
        """steps from parse_action; on_internal(step) handles page/view/reset. -> False if dropped."""
        if steps and all(s[0] in ("down", "up") for s in steps):
            with self.lock:
                self.urgent.extend(steps)
            self.wake.set()
            return True
        if self.queue.qsize() >= self.MAX_QUEUE:
            self.dropped += 1
            return False
        self.queue.put((steps, on_internal))
        self.wake.set()
        return True

    def _press(self, name):
        self.backend.key(name, True)
        with self.lock:
            self.down.append(name)

    def _release(self, name):
        with self.lock:
            if name in self.down:
                self.down.remove(name)
        self.backend.key(name, False)

    def release_all(self, keep=()):
        with self.lock:
            held = [n for n in self.down if n not in keep]
        for name in reversed(held):
            try:
                self._release(name)
            except Exception:  # noqa: BLE001
                pass
        if not keep:
            self.mirror.clear()

    def _mirror_down(self, names):
        for n in names:
            if n not in self.down:
                self._press(n)
                self.sleep(0.008)
            self.mirror.add(n)

    def _mirror_up(self, names):
        for n in reversed(names):
            self.mirror.discard(n)
            if n in self.down:
                self._release(n)
                self.sleep(0.008)

    def service_urgent(self, allow_press=True):
        """Do the mirror presses / releases that are waiting, in order. With allow_press False (a macro holds
        keys) only releases are done; a press waits, and so does everything after it."""
        while True:
            with self.lock:
                if not self.urgent:
                    return
                kind, names = self.urgent[0]
                if kind == "down" and not allow_press:
                    return
                self.urgent.popleft()
            if kind == "down":
                self._mirror_down(names)
            else:
                self._mirror_up(names)

    def _wait(self, seconds, allow_press):
        """Sleep, while still sending waiting mirror releases (and presses when allowed)."""
        if self.sleep is not time.sleep:            # tests: an instant sleep
            self.service_urgent(allow_press)
            self.sleep(seconds)
            return
        end = time.monotonic() + seconds
        while True:
            self.service_urgent(allow_press)
            left = end - time.monotonic()
            if left <= 0:
                return
            self.wake.clear()
            with self.lock:
                pending = bool(self.urgent) and (allow_press or self.urgent[0][0] == "up")
            if pending:
                continue
            self.wake.wait(min(left, 0.05))

    def run_steps(self, steps, on_internal):
        for step in steps:
            self.service_urgent(True)
            if step[0] == "keys":
                names, hold = step[1], step[2]
                try:
                    for n in names:
                        self._press(n)
                        self._wait(0.008, False)
                    self._wait((hold or self.tap_ms) / 1000.0, False)
                finally:
                    for n in reversed(names):
                        if n in self.down:
                            self._release(n)
                            self.sleep(0.008)
            elif step[0] == "down":
                self._mirror_down(step[1])
            elif step[0] == "up":
                self._mirror_up(step[1])
            elif step[0] == "wait":
                self._wait(step[1] / 1000.0, True)
            else:
                on_internal(step)
        self.service_urgent(True)

    def run(self):
        while True:
            try:
                self.service_urgent(True)
            except Exception as exc:  # a failing key device must not kill the MFD
                print("MFD action failed: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
            self.wake.clear()
            with self.lock:
                if self.urgent:
                    continue
            try:
                job = self.queue.get_nowait()
            except queue.Empty:
                self.wake.wait(0.5)
                continue
            if job is None:
                try:
                    self.service_urgent(True)
                except Exception:  # noqa: BLE001
                    pass
                self.release_all()
                return
            self.busy = True
            try:
                self.run_steps(*job)
            except Exception as exc:  # a failing key device must not kill the MFD
                print("MFD action failed: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
                self.release_all(keep=set(self.mirror))     # the finger may still hold a mirror button
            finally:
                self.busy = False

    def stop(self):
        self.queue.put(None)
        self.wake.set()
