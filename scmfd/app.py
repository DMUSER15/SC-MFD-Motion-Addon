"""Starts the MFD: telemetry listener + every enabled surface. Ends cleanly on Ctrl-C, SIGTERM and
SIGHUP (closing the terminal window): decks are blanked, held keys released."""
import os
import signal
import sys
import time

from . import core, crashlog, sim, telemetry


def start_feed(controller, port, demo=False, replay=None, speed=1.0):
    """-> (feeder, problem). Demo/replay feed the store directly; otherwise listen on 127.0.0.1."""
    if demo:
        feeder = sim.DemoFeeder(controller.store)
    elif replay:
        feeder = sim.ReplayFeeder(controller.store, replay, speed)
    else:
        until = time.monotonic() + BIND_WAIT_S
        while True:
            try:
                feeder = telemetry.Listener(controller.store, port)
                break
            except OSError as exc:
                # just restarted with new settings: the previous listener may need a moment to let go
                if getattr(exc, "errno", None) in (98, 48, 10048) and time.monotonic() < until:
                    time.sleep(0.1)
                    continue
                return None, "cannot listen on 127.0.0.1:%d (%s). Is another MFD running?" % (port, exc)
    feeder.start()
    return feeder, ""


def telemetry_port(config):
    """The port to listen on. A port that is not a number, out of range or one of the bridge's own ports
    falls back to the default 61704, which is also what sc_mfd_start.py gives the tee in that case
    (bug fix N8 in 0.4.8: the MFD bound e.g. 61701 and could take a port from the bridge or SimHub).
    -> (port, problem or '')."""
    from . import DEFAULT_PORT, bridge
    port = config.get("port", DEFAULT_PORT)
    problem = bridge.port_problem(port)
    if problem:
        return DEFAULT_PORT, "telemetry port %r cannot be used (%s): using %d" % (port, problem, DEFAULT_PORT)
    return int(port), ""


def _say(text, level=None, exc=None):
    """A message for the person; level error / crash also records it for the crash and error log
    (shown in plain English)."""
    print("MFD: " + text, file=sys.stderr, flush=True)
    if level:
        crashlog.report(level, exc, text=text if exc is None else "", where="" if exc is None else text)


def start_decks(controller, surfaces, missing=None, quiet=False, busy=()):
    """Open a Stream Deck for each deck surface. Surfaces without a deck are added to missing (if
    given) so they can be tried again; quiet = no message for them (the retries). busy = keys of
    decks this MFD already uses (never opened twice)."""
    from . import surface_deck
    decks = []
    found = [d for d in surface_deck.list_decks() if surface_deck.deck_key(d) not in busy]
    for surf in surfaces:
        match = None
        for deck in found:
            try:
                deck.open()
                try:
                    serial = deck.get_serial_number()
                finally:            # bug fix B5: a failed read left the deck open ("in use" until restart)
                    try:
                        deck.close()
                    except Exception:  # noqa: BLE001
                        pass
            except Exception as exc:  # noqa: BLE001
                if not quiet:
                    _say("cannot open a Stream Deck (%s). Close other deck software; on Linux check the udev rule "
                         "(install/sc_mfd_install.py plan)." % exc, "error")
                continue
            if not surf.get("serial") or surf["serial"] == serial:
                match = deck
                break
        if match is None:
            if missing is not None:
                missing.append(surf)
            if not quiet:
                _say("surface %r: no Stream Deck found (enabled in the settings, but none is plugged in or usable)%s"
                     % (surf.get("name"), "; the MFD keeps looking for it every %d s" % RETRY_S if missing is not None else ""),
                     "warning" if missing is not None else "error")
            continue
        found.remove(match)
        try:
            ds = surface_deck.DeckSurface(controller, match, surf)
        except Exception as exc:  # noqa: BLE001  (DeckSurface closes the deck itself: N2)
            if missing is not None:
                missing.append(surf)
            if not quiet:
                _say("surface %r: cannot use this Stream Deck (%s: %s)" % (surf.get("name"), type(exc).__name__, exc), "error")
            continue
        ds.surf = surf
        ds.key = surface_deck.deck_key(match)
        print("MFD: surface %r on %s" % (surf.get("name"), surface_deck.describe(ds.caps)), flush=True)
        if ds.note:
            _say(ds.note)
        decks.append(ds)
    return decks


def _drop_surface(controller, ds):
    """A deck that was unplugged: let go of its held keys and forget its page state."""
    try:
        ds.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        controller.surfaces.remove(ds.state)
    except ValueError:
        pass


def _stamp(paths):
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((p, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((p, None, None))
    return out


def start_windows(controller, config, surfaces):
    """-> (app, windows). Skips windows whose layout is unknown; without PySide6 there are none."""
    try:
        from PySide6 import QtWidgets
        from . import surface_qt
    except ImportError as exc:
        _say("window surfaces skipped: PySide6 is not installed (%s)" % exc, "error", exc)
        return None, []
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    windows = []
    for surf in surfaces:
        if surf.get("layout") not in config["layouts"]:
            _say("surface %r skipped: unknown layout %r" % (surf.get("name"), surf.get("layout")), "error")
            continue
        win = surface_qt.MfdWindow(controller, surf)
        win.show_on_screen()
        print("MFD: surface %r: window%s" % (surf.get("name"), " (full screen)" if surf.get("fullscreen") else ""), flush=True)
        windows.append(win)
    return (app if windows else None), windows


FAIL_LIMIT = 50     # frames in a row (about 3 s) before a failing MFD gives up
BIND_WAIT_S = 2.0   # the telemetry port is tried again this long if it is still busy
RETRY_S = 3         # a missing or unplugged Stream Deck is looked for this often
WATCH_S = 2         # the settings files are checked this often
RELOAD = 10         # run() result: the settings files changed; RELOADED["value"] = (config, catalog)
RELOADED = {}


def run(config, catalog, demo=False, replay=None, speed=1.0, only=None, backend=None, max_seconds=None,
        watch=None, reload=None, key_problem=""):
    """watch = settings files; when one changes, reload() -> (config, catalog) is called and run()
    ends with RELOAD (the caller starts again with RELOADED["value"]). A file that cannot be read
    is reported once and the MFD keeps the settings it has. With reload, SIGHUP (sc_mfd.py restart,
    the control window's Restart MFD) restarts the surfaces in this process the same way.
    backend: a key output kept by the caller across restarts (the virtual keyboard is not removed
    and added again: games and Wine may stutter when an input device appears or disappears)."""
    controller = core.Controller(config, catalog, backend=backend, key_problem=key_problem)
    port, port_problem = telemetry_port(config)
    if port_problem and not (demo or replay):
        _say(port_problem, "error")
    feeder, problem = start_feed(controller, port, demo, replay, speed)
    if problem:
        _say(problem, "error")
        controller.close()
        return 2
    if controller.key_problem:
        _say("key output not available: " + controller.key_problem, "error")
    db = catalog.get("db") or {}
    print("MFD: field database %s (%s, %s), %d items; telemetry %s" % (
        db.get("db_version", "?"), db.get("origin", "?"), db.get("path", "?"), len(catalog["items"]),
        "demo" if demo else ("replay " + replay if replay else "127.0.0.1:%d" % port)), flush=True)
    surfaces = [s for s in config["surfaces"] if s.get("enabled") and (not only or s.get("name") in only or s.get("type") in only)]
    missing = []
    deck_surfs = [s for s in surfaces if s.get("type") == "deck"]
    decks = start_decks(controller, deck_surfs, missing) if deck_surfs else []
    app, windows = start_windows(controller, config, [s for s in surfaces if s.get("type") == "window"]) \
        if any(s.get("type") == "window" for s in surfaces) else (None, [])
    if not decks and not windows and missing:
        _say("waiting for the Stream Deck: switch it on or plug it in (Ctrl-C ends the MFD)")
    if not decks and not windows and not missing:
        _say("no surface could be started (enable one in the configurator).", "error")
        controller.close()
        if hasattr(feeder, "stop"):
            feeder.stop()
        return 3
    from . import config as cfg
    period = 1.0 / cfg.as_int(config.get("fps", 15), 15, 2, 30)
    started = time.monotonic()
    stop = {"why": None}

    def on_signal(signum, _frame):
        if reload is not None and signum == getattr(signal, "SIGHUP", None):
            stop["why"] = "restart requested"
            return
        stop["why"] = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)

    old = {}
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                old[sig] = signal.signal(sig, on_signal)
            except (ValueError, OSError):
                pass

    failures = {"n": 0}
    timers = {"decks": time.monotonic(), "watch": time.monotonic()}
    def watched():
        """The settings files to watch, worked out again each time (bug fix L1: an MFD started on the
        default files did not notice the mfd.json the configurator creates later)."""
        return list(watch() if callable(watch) else (watch or []))

    files = {"seen": _stamp(watched()), "bad": None}

    def look_for_decks(now):
        if now - timers["decks"] < RETRY_S:
            return
        timers["decks"] = now
        for ds in [d for d in decks if d.dead]:
            decks.remove(ds)
            _drop_surface(controller, ds)
            missing.append(ds.surf)
        if not missing:
            return
        want = list(missing)
        del missing[:]
        got = start_decks(controller, want, missing, quiet=True, busy={d.key for d in decks})
        for ds in got:
            _say("surface %r: Stream Deck connected" % ds.surf.get("name"))
        decks.extend(got)

    def settings_changed(now):
        if not watch or reload is None or now - timers["watch"] < WATCH_S:
            return False
        timers["watch"] = now
        stamp = _stamp(watched())
        if stamp == files["seen"]:
            return False
        if stamp != files.get("last"):          # wait until the file has stopped changing
            files["last"] = stamp
            return False
        files["seen"] = stamp
        try:
            RELOADED["value"] = reload()
        except Exception as exc:  # noqa: BLE001
            if files["bad"] != stamp:
                files["bad"] = stamp
                _say("the settings changed but cannot be read (%s: %s); the MFD keeps the previous settings"
                     % (type(exc).__name__, exc), "warning")
            return False
        stop["why"] = "settings changed"
        return True

    def step():
        try:
            controller.tick()
            now = time.monotonic()
            for ds in decks:
                ds.refresh()
                if ds.dead and not ds.reported:
                    ds.reported = True
                    _say("surface %r: %s (it is used again when it is plugged back in)" % (ds.state.name, ds.note), "warning")
            if deck_surfs:
                look_for_decks(now)
            settings_changed(now)
            for win in windows:
                win.refresh()
            failures["n"] = 0
        except Exception as exc:  # noqa: BLE001  one bad frame is logged; a frame that always fails ends the run
            failures["n"] += 1
            crashlog.report("error", exc)
            if failures["n"] >= FAIL_LIMIT:
                crashlog.report("crash", text="Every frame failed for %d frames in a row; the MFD stopped. "
                                "Last error: %s: %s" % (FAIL_LIMIT, type(exc).__name__, exc))
                stop["why"] = "repeated errors"
        return bool(stop["why"]) or controller.quit or (max_seconds is not None and time.monotonic() - started >= max_seconds)

    try:
        if app is not None:
            from PySide6 import QtCore
            timer = QtCore.QTimer()
            def tick():
                if step():
                    for win in windows:          # Qt 6 quit() closes the windows: not a close by the person
                        win.closing = True
                    app.quit()
            timer.timeout.connect(tick)
            timer.start(int(period * 1000))
            # with a Stream Deck in use, closing the touch window must not end the deck too
            app.setQuitOnLastWindowClosed(not deck_surfs)
            crashlog.QT_LOOP["running"] = True
            try:
                app.exec()
            finally:
                crashlog.QT_LOOP["running"] = False
            if not stop["why"] and not controller.quit and not (max_seconds is not None and time.monotonic() - started >= max_seconds):
                stop["why"] = "window closed"
                if deck_surfs:                     # cannot happen with the setting above; kept as a guard
                    _say("the MFD window was closed", "warning")
        else:
            while not step():
                time.sleep(period)
    except KeyboardInterrupt:
        stop["why"] = "SIGINT"
    finally:
        for ds in decks:
            ds.close()
        for win in windows:
            win.closing = True
            win.close()
        if hasattr(feeder, "stop"):
            feeder.stop()
        else:
            feeder.running = False
        controller.close()
        for sig, handler in old.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError, TypeError):
                pass
        print("MFD: closed%s" % ((" (%s)" % stop["why"]) if stop["why"] else ""), flush=True)
    if stop["why"] == "restart requested":
        try:
            RELOADED["value"] = reload()
        except Exception as exc:  # noqa: BLE001
            _say("restart: the settings cannot be read (%s: %s); restarting with the previous settings"
                 % (type(exc).__name__, exc), "warning")
            RELOADED["value"] = (config, catalog)
        return RELOAD
    if stop["why"] == "settings changed":
        return RELOAD
    return 4 if stop["why"] == "repeated errors" else 0
