"""Crash and error logs: one log file per run that had a crash or an error, at most 5 kept.

Every program (sc_mfd.py run / edit / check ..., sc_mfd_start.py) writes a journal of its run while it
works (`.running-<program>-<pid>.log` in the log folder). When the run ends:
  - no error and no crash: the journal is deleted;
  - an error or a crash: it becomes a log file `YYYY-MM-DD_HH-MM-SS_<program>_<crash|error>.log`, with a
    plain-English summary at the top (what happened, what it means, what to try) and the run's output and
    technical details below. Only the 5 newest log files are kept: the oldest is replaced. When the same
    problem happens again in the next run, the newest log is replaced instead (with a repeat count), so one
    recurring problem cannot push out the logs of other problems.
  - a run that never got to close (killed, power off, a crash inside a library such as the Stream Deck or
    Qt driver: faulthandler output) leaves its journal behind; the next start of any MFD program turns it
    into a crash log.

Log folder: ~/.local/state/sc-mfd/logs (Linux), %LOCALAPPDATA%\\sc-mfd\\logs (Windows); env SC_MFD_CRASH_DIR.
`sc_mfd.py logs` lists them, `sc_mfd.py logs show [N]` prints one, `sc_mfd.py logs window` opens a viewer.

Errors are also shown when they happen, in plain English: in the terminal (or the --log file), as a desktop
notification when the program has no terminal (menu entries; at most 3 per run; SC_MFD_NO_POPUPS=1 turns
them off), and as a message box in the configurator.
"""
import atexit
import collections
import datetime
import faulthandler
import io
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback

from . import VERSION, paths

KEEP = 5                      # log files kept
JOURNAL_LIMIT = 1_500_000     # bytes of output written to the live journal
TAIL_LINES = 400              # lines of output kept in memory for the saved log
POPUP_LIMIT = 3
LEVELS = ("warning", "error", "crash")
LOG_RE = re.compile(r"^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_[\w.-]+_(crash|error)\.log$")
_current = None


def log_dir():
    return paths.crash_dir()


# ---------------------------------------------------------------- plain-English explanations

PACKAGES = {  # python module -> (what needs it, Linux (Arch/CachyOS) install, Windows install)
    "PIL": ("drawing every button and display (required)", "sudo pacman -S --needed python-pillow", "py -3 -m pip install --user Pillow"),
    "PySide6": ("touch-screen / monitor windows and the configurator", "sudo pacman -S --needed pyside6", "py -3 -m pip install --user PySide6"),
    "StreamDeck": ("the Stream Deck surface", "pip install --user --break-system-packages streamdeck  (and: sudo pacman -S --needed hidapi)",
                   "py -3 -m pip install --user streamdeck  (and the hidapi.dll next to python.exe)"),
    "evdev": ("key presses on Linux (the virtual keyboard)", "sudo pacman -S --needed python-evdev", ""),
}


def _advice(title, meaning, steps, code):
    return {"title": title, "meaning": meaning, "steps": [s for s in steps if s], "code": code}


def explain(exc=None, text="", where=""):
    """-> {title, meaning, steps[], code}: what a problem means for the person at the desk."""
    msg = "%s: %s" % (type(exc).__name__, exc) if exc is not None else (text or "")
    low = msg.lower()
    cls = type(exc).__name__ if exc is not None else ""
    if isinstance(exc, ImportError) or "no module named" in low:
        mod = (getattr(exc, "name", None) or (re.findall(r"no module named '([\w.]+)'", low) or [""])[0]).split(".")[0]
        mod = {"pil": "PIL", "pyside6": "PySide6", "streamdeck": "StreamDeck", "evdev": "evdev"}.get(mod.lower(), mod)
        need, lin, win = PACKAGES.get(mod, ("this part of the MFD", "", ""))
        return _advice("A Python module is missing: %s" % (mod or "?"),
                       "The MFD needs %s for %s. It is not installed for the Python that runs the MFD (%s)." % (mod, need, sys.executable),
                       ["Install it: %s" % (win if paths.WIN else lin) if (win if paths.WIN else lin) else "Install the Python module %s." % mod,
                        "Or run `python3 install/sc_mfd_install.py plan` in the MFD folder: it lists every missing module and the command.",
                        "Then start the MFD again."], "module:" + mod)
    if "decompressionbomb" in low or "picture too large" in low or "too many frames" in low:
        return _advice("A button picture is too large",
                       "A picture or animation picked for a button or display is bigger than the MFD allows (16 megapixels, "
                       "32 MB per file, 240 frames), so it is not shown.",
                       ["Open the configurator, find the button with that picture (the file name is in the details) and pick a smaller one.",
                        "Shrink it with any image editor; a key needs at most 288 x 288 pixels."], "picture-size")
    if ("address already in use" in low or "errno 98" in low or "winerror 10048" in low) or ("cannot listen" in low):
        return _advice("The telemetry port is already in use",
                       "Another program is already listening on the MFD's telemetry port, most often a second copy of the "
                       "MFD that is still running. This copy cannot receive game data.",
                       ["Close the other MFD: `python3 sc_mfd_start.py stop`, or end `sc_mfd.py run` in the task manager.",
                        "If nothing else should be running, change the port in the configurator (Surfaces and settings > "
                        "Telemetry port) to a free one from 61704-61708 or 61720-61739, and run the installer's apply again."],
                       "port-in-use")
    if ("uinput" in low and ("permission" in low or "errno 13" in low or "denied" in low)) or "/dev/uinput" in low:
        return _advice("No permission to press keys for you",
                       "The MFD sends key presses through the Linux virtual keyboard (/dev/uinput) and is not allowed to open it. "
                       "The display still works; buttons with key actions do nothing.",
                       ["Run `python3 install/sc_mfd_install.py plan` and install the udev rule it prints (one sudo command).",
                        "Unplug nothing; log out and back in once (or reboot), then `python3 sc_mfd.py check` should show key output = uinput."],
                       "uinput-permission")
    if "key output" in low and "not available" in low:
        return _advice("Key presses are switched off",
                       "The MFD could not set up keyboard output, so buttons with key actions do nothing. The display still works.",
                       ["Run `python3 sc_mfd.py check` to see why (missing python-evdev, or the udev rule for /dev/uinput).",
                        "`python3 install/sc_mfd_install.py plan` prints the fixes."], "keys-off")
    if "no stream deck found" in low:
        return _advice("No Stream Deck connected",
                       "A Stream Deck surface is switched on in the settings, but no deck is plugged in or switched on. "
                       "The MFD keeps looking for it every few seconds and uses it as soon as it appears; the rest of the MFD runs normally.",
                       ["Switch the deck on or plug it in (straight into the PC, not a passive hub); nothing else is needed.",
                        "If it is on and still not found: `python3 sc_mfd.py decks`, and the udev rule from "
                        "`python3 install/sc_mfd_install.py plan` (then unplug and replug the deck).",
                        "Not using a deck? Switch the Stream Deck surface off in the configurator (Surfaces and settings)."],
                       "deck-missing")
    if "stream deck" in low or "streamdeck" in low or "hid" in cls.lower() or "transporterror" in low:
        lost = "lost" in low or "errno 19" in low or "no such device" in low or "errno 5" in low
        return _advice("The Stream Deck stopped answering" if lost else "The Stream Deck cannot be used",
                       ("The Stream Deck was unplugged, lost power, or the USB connection reset while the MFD was running."
                        if lost else "The MFD found a Stream Deck but could not open it. Usually another program owns it "
                        "(the Elgato app, OpenDeck, streamdeck-ui, StreamController), or Linux does not let you use it yet."),
                       ["Close every other Stream Deck program.",
                        "Plug the deck straight into the PC (not a passive hub) and wait 5 seconds.",
                        "Linux: install the udev rule from `python3 install/sc_mfd_install.py plan`, then unplug and replug the deck.",
                        "Run `python3 sc_mfd.py decks`: the deck should be listed with its key grid.",
                        "The running MFD uses the deck again by itself once it can open it; if not, start the MFD again."],
                       "deck-lost" if lost else "deck-open")
    if "qt.qpa" in low or "could not load the qt platform plugin" in low or "xcb" in low and "plugin" in low or "cannot connect to x server" in low:
        return _advice("The window system did not let the MFD open a window",
                       "Qt (PySide6) could not connect to the desktop. This happens when the MFD is started without a desktop "
                       "session (ssh, a service) or when a Qt platform plugin is missing.",
                       ["Start it from the desktop menu or a terminal inside the desktop.",
                        "On COSMIC / Wayland, try once with `QT_QPA_PLATFORM=xcb python3 sc_mfd.py run` (needs xorg-xwayland).",
                        "Arch/CachyOS: `sudo pacman -S --needed qt6-wayland` adds the Wayland plugin."], "qt-platform")
    if "ship database" in low or "shipdb" in low:
        return _advice("The ship database could not be used",
                       "The ship view draws ships from sc_mfd_shipdb.json (it comes with the MFD; `sc_mfd.py shipdb` shows which copy is used). The file is "
                       "missing, unreadable or not a ship database, so each ship is drawn with an outline guessed from its name, without its weapons, turrets or gear.",
                       ["Run `python3 sc_mfd.py shipdb install`: it puts the ship database that comes with the MFD into %s "
                        "(your styles are kept)." % paths.config_dir(),
                        "Or pick the file in the configurator: Surfaces and settings > Ship database.",
                        "If the details say it cannot be read, open it in a text editor, or run `python3 sc_mfd.py shipdb install --replace` (a backup of yours is kept)."], "shipdb")
    if cls == "JSONDecodeError" or "expecting value" in low or "expecting ',' delimiter" in low or "cannot read the configuration" in low:
        return _advice("A settings file is damaged",
                       "One of the MFD's JSON files cannot be read (a missing comma or bracket, or the file was cut off). "
                       "The line and column in the details show where.",
                       ["The configurator keeps the previous version as <file>.bak next to it: copy it back over the damaged file.",
                        "Or rename the damaged file and run `python3 sc_mfd.py init` to make a fresh one from the defaults.",
                        "Your files are in %s." % paths.config_dir()], "json")
    if isinstance(exc, PermissionError) or "permission denied" in low:
        return _advice("No permission to use a file or device",
                       "The MFD was not allowed to open something it needs (the file or device is in the details).",
                       ["Check that the file belongs to you: `ls -l <path>`.",
                        "Do not run the MFD with sudo; it is meant to run as you."], "permission")
    if isinstance(exc, FileNotFoundError) or "no such file" in low:
        return _advice("A file the MFD needs is missing",
                       "A file named in the settings (a picture, recording, ship database or the bridge) does not exist (see details).",
                       ["Check the path in the details; fix it in the configurator or put the file back.",
                        "Run `python3 sc_mfd.py check` for the overall picture."], "missing-file")
    if isinstance(exc, MemoryError):
        return _advice("The computer ran out of memory",
                       "The MFD could not get the memory it needed, usually because of very large pictures or animations.",
                       ["Use smaller pictures on buttons and in views.", "Close other programs and start the MFD again."], "memory")
    if "bridge was not found" in low or "run the bridge installer first" in low:
        return _advice("The SC motion bridge was not found",
                       "The MFD launcher starts the bridge's own launcher, but could not find the bridge on this PC.",
                       ["Install the SC Motion Haptic Bridge first (its installer), or",
                        "set SC_BRIDGE_DIR to the bridge repository folder, e.g. `SC_BRIDGE_DIR=~/SC-Motion-Haptic-Bridge python3 sc_mfd_start.py`.",
                        "`python3 sc_mfd.py check` shows where the MFD looked."], "no-bridge")
    if "ended with exit code" in low:
        return _advice("The program stopped with an error code",
                       "It ended early. The output section of this log shows the last messages before it stopped; the first "
                       "message there that mentions a problem is the cause.",
                       ["Read the last lines of the output section below.", "Run `python3 sc_mfd.py check`."], "exit-code")
    if "every frame failed" in low:
        return _advice("The MFD kept failing to draw and stopped",
                       "Drawing the buttons or the display failed again and again, so the MFD closed instead of hanging. "
                       "The first error in this log is the cause.",
                       ["Look at the first problem in this log; it usually names a button picture or a setting.",
                        "Undo the last change in the configurator (or restore mfd.json.bak) and start again."], "frame-loop")
    if "no surface could be started" in low:
        return _advice("Nothing to show the MFD on",
                       "No touch screen, monitor window or Stream Deck could be started, so the MFD closed.",
                       ["Open the configurator > Surfaces and settings and tick 'Start this surface with the MFD' for at least one surface.",
                        "For a Stream Deck: see the messages above this one (usually the deck is in use by another program)."],
                       "no-surface")
    if "ended without closing" in low:
        hard = "fatal python error" in low or "segmentation fault" in low
        return _advice("The MFD crashed inside a library" if hard else "The MFD was stopped without closing",
                       ("A library the MFD uses (Qt, the Stream Deck driver or Pillow) crashed the program; the "
                        "details show where." if hard else
                        "The program ended without its normal shutdown: it was killed (task manager, `kill -9`, the launcher "
                        "giving up after 5 s), the PC lost power, or the session ended."),
                       ["If it happens again, note what you were doing and keep this log.",
                        "Update Qt / the Stream Deck library (pacman -Syu) if the details name them.",
                        "Start the MFD again; nothing needs to be cleaned up."], "hard-crash" if hard else "killed")
    return _advice("Unexpected error" + (" in %s" % where if where else ""),
                   "Something went wrong that the MFD does not have a specific explanation for. The details below show "
                   "exactly where, which is what is needed to fix it.",
                   ["Start the MFD again; if it happens again, keep this log file and send it with a note of what you were doing.",
                    "Run `python3 sc_mfd.py check` to rule out a settings or installation problem."], "unexpected:" + cls)


def where_of(tb):
    """The last place in the MFD's own code in a traceback: 'render.py line 120 (render_button)'."""
    best = ""
    root = paths.ROOT
    for fr in traceback.extract_tb(tb) if tb else []:
        if os.path.abspath(fr.filename).startswith(root):
            best = "%s line %d (%s)" % (os.path.relpath(fr.filename, root), fr.lineno, fr.name)
    return best


def format_box(advice, level, detail="", log_hint=""):
    head = {"crash": "SC MFD CRASH", "error": "SC MFD ERROR", "warning": "SC MFD WARNING"}[level]
    lines = ["", "=" * 18 + " " + head + " " + "=" * 18, advice["title"], "", advice["meaning"], ""]
    if advice["steps"]:
        lines.append("What to try:")
        lines += ["  %d. %s" % (i + 1, s) for i, s in enumerate(advice["steps"])]
    if detail:
        lines += ["", "Details: " + detail]
    if log_hint:
        lines += [log_hint]
    lines.append("=" * (len(head) + 38))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the run journal

class _Tee(io.TextIOBase):
    """Writes to the original stream and into the run log."""

    def __init__(self, orig, runlog):
        self.orig = orig
        self.runlog = runlog

    def write(self, text):
        try:
            if self.orig is not None:
                self.orig.write(text)
        except Exception:  # noqa: BLE001  a closed terminal must not stop the MFD
            pass
        self.runlog.output(text)
        return len(text)

    def flush(self):
        try:
            if self.orig is not None:
                self.orig.flush()
        except Exception:  # noqa: BLE001
            pass

    def isatty(self):
        try:
            return bool(self.orig is not None and self.orig.isatty())
        except Exception:  # noqa: BLE001
            return False

    @property
    def encoding(self):
        return getattr(self.orig, "encoding", "utf-8")


class RunLog:
    def __init__(self, program, argv=None, folder=None, notify=None, clock=time.time):
        self.program = re.sub(r"[^\w.-]+", "-", program).strip("-") or "mfd"
        self.argv = list(argv if argv is not None else sys.argv)
        self.folder = folder or log_dir()
        self.clock = clock
        self.started = clock()
        self.lock = threading.RLock()
        self.tail = collections.deque(maxlen=TAIL_LINES)
        self.partial = ""
        self.problems = collections.OrderedDict()   # signature -> record
        self.written = 0
        self.journal = None
        self.journal_path = None
        self.saved_path = None
        self.finished = False
        self.popups = 0
        self.notify = notify if notify is not None else _notify
        self.ui_hook = None          # set by the configurator: callable(level, advice, detail)
        self.orig = (sys.stdout, sys.stderr, sys.excepthook, getattr(threading, "excepthook", None))
        self.installed = False

    # ---- set up
    def header(self):
        return ["SC MFD %s - %s" % (VERSION, self.program),
                "started    : %s" % datetime.datetime.fromtimestamp(self.started).strftime("%Y-%m-%d %H:%M:%S"),
                "command    : %s" % " ".join(self.argv),
                "python     : %s %s" % (sys.executable, platform.python_version()),
                "system     : %s" % platform.platform(),
                "desktop    : %s / %s" % (os.environ.get("XDG_CURRENT_DESKTOP", "-"), os.environ.get("XDG_SESSION_TYPE", "-")),
                "config     : %s" % paths.config_dir(),
                "pid        : %d" % os.getpid()]

    def install(self, capture=True):
        """Start the journal, catch uncaught exceptions (all threads) and hard crashes."""
        os.makedirs(self.folder, exist_ok=True)
        adopt_orphans(self.folder, exclude_pid=os.getpid())
        self.journal_path = os.path.join(self.folder, ".running-%s-%d.log" % (self.program, os.getpid()))
        self.journal = open(self.journal_path, "w", encoding="utf-8", errors="replace", buffering=1)
        self.journal.write("\n".join(self.header()) + "\n\n--- output ---\n")
        try:
            faulthandler.enable(file=self.journal, all_threads=True)
        except (ValueError, OSError, io.UnsupportedOperation):
            pass
        if capture:
            sys.stdout = _Tee(sys.stdout, self)
            sys.stderr = _Tee(sys.stderr, self)
        sys.excepthook = self._excepthook
        if hasattr(threading, "excepthook"):
            threading.excepthook = self._thread_hook
        atexit.register(self.finish)
        self.installed = True
        return self

    def uninstall(self):
        if not self.installed:
            return
        sys.stdout, sys.stderr, sys.excepthook = self.orig[0], self.orig[1], self.orig[2]
        if self.orig[3] is not None:
            threading.excepthook = self.orig[3]
        try:
            faulthandler.disable()
        except Exception:  # noqa: BLE001
            pass
        try:
            atexit.unregister(self.finish)
        except Exception:  # noqa: BLE001
            pass
        self.installed = False

    # ---- output
    def output(self, text):
        with self.lock:
            stamp = time.strftime("%H:%M:%S ")
            self.partial += text
            *done, self.partial = self.partial.split("\n")
            for line in done:
                self.tail.append(stamp + line)
                if self.journal and self.written < JOURNAL_LIMIT:
                    self.written += len(line) + 10
                    try:
                        self.journal.write(stamp + line + "\n")
                        if self.written >= JOURNAL_LIMIT:
                            self.journal.write("[journal limit reached; the last %d lines are kept in memory]\n" % TAIL_LINES)
                    except (OSError, ValueError):
                        pass

    # ---- problems
    def report(self, level="error", exc=None, text="", where="", tb=None, quiet=False):
        """Record a problem and show it in plain English. -> the advice dict."""
        if level not in LEVELS:
            level = "error"
        tb = tb if tb is not None else (exc.__traceback__ if exc is not None else None)
        where = where or where_of(tb)
        advice = explain(exc, text, where)
        detail = ("%s: %s" % (type(exc).__name__, exc) if exc is not None else text).strip()
        if where:
            detail += "  [%s]" % where
        sig = (advice["code"], where, detail[:200])
        now = self.clock()
        with self.lock:
            rec = self.problems.get(sig)
            first = rec is None
            if first:
                rec = self.problems[sig] = {"level": level, "advice": advice, "detail": detail, "count": 0, "first": now,
                                            "last": now, "trace": "".join(traceback.format_exception(type(exc), exc, tb)) if exc is not None and tb else ""}
            rec["count"] += 1
            rec["last"] = now
            if LEVELS.index(level) > LEVELS.index(rec["level"]):
                rec["level"] = level
        if first and not quiet:
            hint = ("A log of this run will be saved in %s when the MFD closes." % self.folder) if level != "warning" else ""
            box = format_box(advice, level, detail, hint)
            target = self.orig[1] if self.orig[1] is not None else sys.__stderr__
            try:
                target.write(box)
                target.flush()
            except Exception:  # noqa: BLE001
                pass
            self.output(box)
            if rec["trace"] and self.journal:
                self.output(rec["trace"])
            if level != "warning":
                self._popup(level, advice, detail)
        return advice

    def _popup(self, level, advice, detail):
        if self.ui_hook is not None:
            try:
                self.ui_hook(level, advice, detail)
                return
            except Exception:  # noqa: BLE001
                pass
        if self.popups >= POPUP_LIMIT or os.environ.get("SC_MFD_NO_POPUPS") == "1":
            return
        try:
            tty = self.orig[1] is not None and self.orig[1].isatty()
        except Exception:  # noqa: BLE001
            tty = False
        if tty:
            return
        self.popups += 1
        self.notify("SC MFD: " + advice["title"], advice["meaning"] + ("\nTry: " + advice["steps"][0] if advice["steps"] else ""))

    def _excepthook(self, etype, value, tb):
        if issubclass(etype, KeyboardInterrupt):
            return self.orig[2](etype, value, tb)
        # inside a Qt slot the program goes on: an error; at top level the program ends: a crash
        self.report("error" if _in_qt_loop() else "crash", value, tb=tb)

    def _thread_hook(self, args):
        if args.exc_type is SystemExit:
            return
        self.report("crash", args.exc_value, tb=args.exc_traceback,
                    where="thread %s: %s" % (getattr(args.thread, "name", "?"), where_of(args.exc_traceback)))

    def worst(self):
        with self.lock:
            levels = [r["level"] for r in self.problems.values()]
        return max(levels, key=LEVELS.index) if levels else None

    # ---- end of run
    def render(self, exit_code=None, orphan_text=None):
        worst = self.worst() or "error"
        out = self.header()
        ended = datetime.datetime.fromtimestamp(self.clock()).strftime("%Y-%m-%d %H:%M:%S")
        out += ["ended      : %s (exit code %s)" % (ended, exit_code), "result     : %s" % worst.upper(), ""]
        out.append("=== WHAT HAPPENED (plain English) ===")
        with self.lock:
            recs = [r for r in self.problems.values()]
        recs.sort(key=lambda r: -LEVELS.index(r["level"]))
        for n, r in enumerate(recs, 1):
            a = r["advice"]
            out += ["", "%d. [%s] %s%s" % (n, r["level"].upper(), a["title"], (" (x%d)" % r["count"]) if r["count"] > 1 else ""),
                    "   " + a["meaning"]]
            if a["steps"]:
                out.append("   What to try:")
                out += ["     - " + s for s in a["steps"]]
            out.append("   Details: " + r["detail"])
            out.append("   First seen %s, last seen %s" % (time.strftime("%H:%M:%S", time.localtime(r["first"])),
                                                         time.strftime("%H:%M:%S", time.localtime(r["last"]))))
        traces = [r["trace"] for r in recs if r["trace"]]
        if traces:
            out += ["", "=== TECHNICAL DETAILS ==="] + traces
        out += ["", "=== OUTPUT OF THIS RUN (last %d lines) ===" % TAIL_LINES]
        with self.lock:
            out += list(self.tail) + ([self.partial] if self.partial else [])
        if orphan_text:
            out += ["", "=== JOURNAL ===", orphan_text]
        return "\n".join(out) + "\n"

    def signature(self):
        with self.lock:
            return ",".join(sorted({r["advice"]["code"] + "@" + r["detail"][:80] for r in self.problems.values() if r["level"] != "warning"}))

    def finish(self, exit_code=None):
        """End of run: save a log if anything went wrong, else drop the journal. Safe to call twice."""
        if self.finished:
            return self.saved_path
        self.finished = True
        if exit_code not in (None, 0) and not any(r["level"] != "warning" for r in self.problems.values()):
            self.report("error", text="The program ended with exit code %s (see the output above for the reason)." % exit_code, quiet=True)
        try:
            faulthandler.disable()
        except Exception:  # noqa: BLE001
            pass
        bad = any(r["level"] != "warning" for r in self.problems.values())
        if bad:
            try:
                self.saved_path = save_log(self.folder, self.program, self.worst(), self.render(exit_code),
                                           self.signature(), self.clock())
                msg = "MFD: a log of this run's problems was saved: %s\n" % self.saved_path
                try:
                    (self.orig[1] or sys.__stderr__).write(msg)
                except Exception:  # noqa: BLE001
                    pass
            except OSError as exc:
                try:
                    (self.orig[1] or sys.__stderr__).write("MFD: could not save the error log (%s)\n" % exc)
                except Exception:  # noqa: BLE001
                    pass
        try:
            if self.journal:
                self.journal.close()
            if self.journal_path and os.path.exists(self.journal_path):
                os.remove(self.journal_path)
        except OSError:
            pass
        self.uninstall()
        return self.saved_path


# ---------------------------------------------------------------- the log folder

QT_LOOP = {"running": False}   # set while a Qt event loop runs: an exception in a slot does not end the program


def _in_qt_loop():
    return QT_LOOP["running"]


def list_logs(folder=None):
    """-> [(path, mtime)] newest first."""
    folder = folder or log_dir()
    try:
        names = [n for n in os.listdir(folder) if LOG_RE.match(n)]
    except OSError:
        return []
    out = []
    for n in names:
        p = os.path.join(folder, n)
        try:
            out.append((p, os.path.getmtime(p)))
        except OSError:
            pass
    return sorted(out, key=lambda x: (x[1], x[0]), reverse=True)


SIG_LINE = "signature  : "
REPEAT_LINE = "repeats    : "


def _read_head(path, lines=16):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return [fh.readline().rstrip("\n") for _ in range(lines)]
    except OSError:
        return []


def redact(text):
    """The home folder (its name is the user name) -> ~, so a log can be shared as it is."""
    home = os.path.expanduser("~").rstrip("/\\")
    if len(home) < 3 or not text:
        return text
    flags = re.I if os.name == "nt" else 0
    for h in sorted({home, home.replace("\\", "/"), os.path.realpath(home)}, key=len, reverse=True):
        text = re.sub(r"(?<![A-Za-z0-9_.-])" + re.escape(h) + r"(?![A-Za-z0-9_.-])", "~", text, flags=flags)
    # the user name also sits in mount paths of other drives, e.g. /run/media/<user>/Linux Games (bug fix S3)
    user = os.path.basename(home)
    if user and len(user) >= 2:
        text = re.sub(r"(/(?:run/media|media|mnt)/)" + re.escape(user) + r"(?=/|$|\s)", r"\1<user>", text, flags=flags)
    return text


def save_log(folder, program, level, text, signature="", when=None):
    """Write a log file; keep the KEEP newest; a repeat of the newest log's problem replaces it."""
    os.makedirs(folder, exist_ok=True)
    when = when or time.time()
    signature = redact(signature)
    repeats = 1
    logs = list_logs(folder)
    if logs and signature:
        head = _read_head(logs[0][0])
        old_sig = next((h[len(SIG_LINE):] for h in head if h.startswith(SIG_LINE)), None)
        if old_sig == signature and ("_%s_" % program) in os.path.basename(logs[0][0]):
            repeats = 1 + next((int(h[len(REPEAT_LINE):].split()[0]) for h in head if h.startswith(REPEAT_LINE)
                                and h[len(REPEAT_LINE):].split()[0].isdigit()), 1)
            os.remove(logs[0][0])
            logs = logs[1:]
    name = "%s_%s_%s.log" % (time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(when)), program, level if level == "crash" else "error")
    path = os.path.join(folder, name)
    n = 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, name.replace(".log", "-%d.log" % n))
    text = redact(text)
    lines = text.split("\n")
    extra = [SIG_LINE + signature, REPEAT_LINE + ("%d (the same problem in %d runs in a row; this is the latest)" % (repeats, repeats) if repeats > 1 else "1")]
    text = "\n".join(lines[:1] + extra + lines[1:])
    from . import fsutil
    fsutil.write_text(path, text)
    for old, _t in list_logs(folder)[KEEP:]:
        try:
            os.remove(old)
        except OSError:
            pass
    return path


def _pid_alive(pid):
    if pid <= 0:
        return False
    if paths.WIN:
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259    # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _process_start_time(pid):
    """Wall-clock start time of a running process, or None when it cannot be told."""
    try:
        if paths.WIN:
            import ctypes
            from ctypes import wintypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]
                if not ctypes.windll.kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    return None
                ft = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime     # 100 ns since 1601
                return ft / 1e7 - 11644473600.0
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        with open("/proc/%d/stat" % pid, "rb") as fh:
            ticks = int(fh.read().rsplit(b")", 1)[1].split()[19])               # field 22: start time
        with open("/proc/stat", "rb") as fh:
            btime = next(int(line.split()[1]) for line in fh if line.startswith(b"btime"))
        return btime + ticks / float(os.sysconf("SC_CLK_TCK"))
    except Exception:  # noqa: BLE001
        return None


def _pid_started_after(pid, journal_path, slack=5.0):
    """True when the process now using pid started after the journal was created: the journal's own run
    is gone and its pid was reused by another program (bug fix L8; Windows reuses pids quickly)."""
    started = _process_start_time(pid)
    if started is None:
        return False
    try:
        st = os.stat(journal_path)
        born = getattr(st, "st_birthtime", None) or (st.st_ctime if paths.WIN else None)
        if born is None:                       # Linux: the first line of the journal holds the start time
            with open(journal_path, "r", encoding="utf-8", errors="replace") as fh:
                head = [fh.readline() for _ in range(3)]
            stamp = next((line.split(":", 1)[1].strip() for line in head if line.startswith("started")), "")
            born = time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S")) if stamp else None
    except (OSError, ValueError, StopIteration):
        return False
    return born is not None and started > born + slack


def adopt_orphans(folder=None, exclude_pid=None):
    """Journals of runs that never closed -> crash logs. -> list of saved paths."""
    folder = folder or log_dir()
    saved = []
    try:
        names = os.listdir(folder)
    except OSError:
        return saved
    for n in sorted(names):
        m = re.match(r"^\.running-([\w.-]+)-(\d+)\.log$", n)
        if not m:
            continue
        pid = int(m.group(2))
        path = os.path.join(folder, n)
        if pid == exclude_pid or (_pid_alive(pid) and not _pid_started_after(pid, path)):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                journal = fh.read()
            when = os.path.getmtime(path)
        except OSError:
            continue
        rl = RunLog(m.group(1), argv=[], folder=folder, notify=lambda *_a: None, clock=lambda: when)
        rl.started = when
        hard = "Fatal Python error" in journal or "Segmentation fault" in journal
        rl.report("crash", text="The %s run (pid %d) ended without closing.%s" % (
            m.group(1), pid, " Fatal Python error (faulthandler): see the journal." if hard else ""), quiet=True)
        rl.header = lambda prog=m.group(1), t=when: [
            "SC MFD %s - %s (a run that never closed, found at the next start)" % (VERSION, prog),
            "last written: %s (the run's own details are in the JOURNAL section)" % datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")]
        text = rl.render("unknown", orphan_text=journal[-200_000:])
        try:
            saved.append(save_log(folder, m.group(1), "crash", text, rl.signature(), when))
            os.remove(path)
        except OSError:
            continue
    return saved


def _notify(title, body):
    """A desktop notification (no terminal to show the message in). Never blocks, never raises."""
    try:
        if paths.WIN:
            import ctypes

            def box():
                ctypes.windll.user32.MessageBoxW(None, body, title, 0x30 | 0x40000)   # warning icon, topmost
            threading.Thread(target=box, daemon=True).start()
        elif shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-a", "SC MFD", "-u", "critical", "-i", "dialog-warning", title, body],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- module-level helpers

def start(program, argv=None, capture=True, **kw):
    """Start logging this run (once per process). -> the RunLog."""
    global _current
    if _current is None:
        _current = RunLog(program, argv, **kw).install(capture=capture)
    return _current


def current():
    return _current


def report(level="error", exc=None, text="", where="", quiet=False):
    """Report a problem through the current run log (or just print it when logging is not running)."""
    if _current is not None:
        return _current.report(level, exc, text, where, quiet=quiet)
    advice = explain(exc, text, where)
    if not quiet:
        box = format_box(advice, level if level in LEVELS else "error",
                         ("%s: %s" % (type(exc).__name__, exc)) if exc is not None else text)
        out = sys.stderr or sys.__stderr__
        if out is not None:
            try:
                out.write(box)
            except Exception:  # noqa: BLE001
                out = None
        if out is None and level in ("error", "crash"):
            _notify("SC MFD: " + advice["title"], advice["meaning"])   # pythonw: no console (bug fix L5)
    return advice


def finish(exit_code=None):
    global _current
    rl, _current = _current, None
    return rl.finish(exit_code) if rl is not None else None


def log_title(path):
    """The first problem's title in a saved log (for lists)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.match(r"^1\. \[(\w+)\] (.*)$", line.strip())
                if m:
                    return "%s: %s" % (m.group(1).lower(), m.group(2))
    except OSError:
        pass
    return "?"
