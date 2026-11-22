#!/usr/bin/env python3
"""sc_mfd_start.py - the bridge's motion launcher, with the MFD.

Runs the bridge's own launcher (sc_start.py on Linux, sc_start_win.py on Windows) unchanged,
in this process, and starts the MFD (sc_mfd.py run) before it and closes it after it.

How the MFD gets its telemetry depends on the bridge (contract v1, contract/CONTRACT.md):
  taps mode    the bridge's field database says it sends add-on copies itself: the launcher is not
               changed at all (the tap file is written by install/sc_mfd_install.py apply).
  compat mode  older bridges: the bridge is started through compat/sc_mfd_tee.py (module form, so the
               launcher still sees lm_simhub4t.py), which adds a copy for the MFD. If that tee does not
               know the installed lm_simhub4t.py, the normal bridge is started: motion as usual, the
               MFD shows NO DATA.
The MFD's port is read from its own configuration (one setting, used by the MFD and the tee).

  python3 sc_mfd_start.py          start everything
  python3 sc_mfd_start.py stop     the launcher's stop + close the MFD (never the configurator)

Env: SC_MFD_NO_UI=1 does not start the MFD (tee only). SC_BRIDGE_DIR = the bridge repository if it
is not found. Everything the bridge launcher reads (SC_START_*, SC_BRIDGE_SCRIPT, ...) applies.
First run of the MFD tee: first-run procedure (nobody in the rig, cabinet off, check SimHub's
Game input page first).
"""
import os
import re
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
COMPAT = os.path.join(HERE, "compat")
TEE = os.path.join(COMPAT, "sc_mfd_tee.py")
MFD = os.path.join(HERE, "sc_mfd.py")
WIN = os.name == "nt"
RUN_RE = re.compile(r"sc_mfd\.py['\"]?\s+run(\s|$)")

from scmfd import DEFAULT_PORT, bridge, crashlog, fielddb  # noqa: E402


def load_launcher(where):
    """-> (S = sc_start module, main, stop, text for the last line)."""
    if WIN:
        if not where.get("install"):
            sys.exit("MFD start: no %%USERPROFILE%%\\sc-motion\\sc_start_win.py. Run the bridge installer first.")
        sys.path.insert(0, where["install"])
        import sc_start_win as W
        W.patch()
        return W.S, W.main, W.cmd_stop, "bridge and capture server stopped; SimHub and the RSI Launcher left running"
    if not where.get("launcher") or not os.path.isfile(where["launcher"]):
        sys.exit("MFD start: the SC motion bridge was not found (%s). Install it, or set SC_BRIDGE_DIR "
                 "to its repository." % where.get("how"))
    sys.path.insert(0, os.path.dirname(where["launcher"]))
    import sc_start as S
    return S, S.main, S.cmd_stop, "bridge and capture server stopped; SimHub left running"


def mfd_port():
    """The port from the MFD's own configuration (the one setting both sides use)."""
    try:
        from scmfd import config as cfg
        lay, _items = cfg.user_files()
        port = int(cfg.load(lay).get("port", DEFAULT_PORT))
        return port if not bridge.port_problem(port) else DEFAULT_PORT
    except Exception:  # noqa: BLE001
        return DEFAULT_PORT


def use_mfd_tee(S, port):
    """Compat mode: start the bridge through the MFD tee if it supports the bridge script."""
    r = subprocess.run([sys.executable, TEE, "check", S.BRIDGE_SCRIPT], capture_output=True, text=True,
                       env=dict(os.environ, SC_MFD_PORT=str(port)))
    text = (r.stdout + r.stderr).strip().splitlines()[-1:] or ["no answer"]
    if r.returncode != 0:
        S.say("WARNING: MFD tee not used (%s). Starting the normal bridge; the MFD gets no live data." % text[0], speak=True)
        return False
    # module form: the launcher's _program() sees lm_simhub4t.py, so its leftover check and stop find it
    S.BRIDGE_CMD = [sys.executable, "-u", "-msc_mfd_tee", S.BRIDGE_SCRIPT, "print"]
    original = S.start_logged

    def start_logged(cmd, name, logname, **kw):
        if cmd is S.BRIDGE_CMD:
            env = dict(kw.pop("env", None) or os.environ)
            env["PYTHONPATH"] = COMPAT + ((os.pathsep + env["PYTHONPATH"]) if env.get("PYTHONPATH") else "")
            env["SC_MFD_PORT"] = str(port)
            kw["env"] = env
        return original(cmd, name, logname, **kw)
    S.start_logged = start_logged
    S.say("MFD tee: " + text[0])
    return True


def mfd_runs(S):
    """[(pid, cmd)] of running `sc_mfd.py run` processes (not the configurator)."""
    return [(pid, cmd) for pid, cmd in S.scan(os.path.basename(MFD).lower()) if RUN_RE.search(cmd) and pid != os.getpid()]


def stop_mfd(S, proc=None):
    if proc is not None and proc.poll() is None:
        S.say("stopping MFD")
        try:
            if WIN:     # the MFD was started in its own process group: Ctrl-Break lets it clean up
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                proc.send_signal(signal.SIGINT)
            proc.wait(5)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            proc.terminate()
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()
    for pid, _cmd in mfd_runs(S):
        S.say("stopping MFD (pid %d)" % pid)
        S.stop_pid(pid, "MFD")


def start_mfd(S):
    if os.environ.get("SC_MFD_NO_UI") == "1":
        return None
    os.makedirs(S.LOG_DIR, exist_ok=True)
    cmd = [sys.executable, "-u", MFD, "run"]
    kw = {"stdin": subprocess.DEVNULL}
    if WIN:
        kw["creationflags"] = 0x00000200     # CREATE_NEW_PROCESS_GROUP (for Ctrl-Break)
    if hasattr(S, "start_logged"):
        proc, _log = S.start_logged(cmd, "MFD", "mfd.log", **kw)     # rotating log, 5 MB
        return proc
    log = os.path.join(S.LOG_DIR, "mfd.log")
    with open(log, "ab") as fh:
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, **kw)
    S.say("MFD started (log %s)" % log)
    return proc


def main(argv):
    if argv[1:] not in ([], ["stop"]):
        print(__doc__)
        return 1
    where = bridge.locate()
    S, launcher_main, launcher_stop, last_line = load_launcher(where)
    if argv[1:] == ["stop"]:
        launcher_stop()
        stop_mfd(S)
        return 0
    try:
        _db, info, problems = fielddb.load(where)
        mode, taps = info["mode"], info.get("taps") or {}
    except fielddb.DbError as exc:
        problems, mode, taps = [str(exc)], "compat", {}
    for p in problems:
        S.say("MFD: " + p)
    port = mfd_port()
    start_ui = True
    if mode == "taps":
        S.say("MFD: the bridge sends the MFD its telemetry (taps mode, port %d)" % port)
        if taps.get("run"):     # the bridge launcher starts add-ons itself (contract section 3 "run")
            S.say("MFD: the bridge launcher starts the MFD itself; the normal menu entry is enough")
            start_ui = False
        use = True
    else:
        use = use_mfd_tee(S, port)
    code = 0
    mfd = None
    try:
        stop_mfd(S)                      # a leftover MFD would hold the port
        mfd = start_mfd(S) if start_ui else None
        if not use:
            S.say("MFD: showing NO DATA until the tee supports this bridge version")
        launcher_main()
    except KeyboardInterrupt:
        print()
        S.say("interrupted")
    except SystemExit as exc:            # the launcher stopped (fail()); keep its exit code
        code = exc.code if isinstance(exc.code, int) else 1
    finally:
        S.cleanup()
        stop_mfd(S, mfd)
        S.say(last_line + "; MFD closed")
        if os.environ.get("SC_START_HOLD") == "1" and sys.stdin.isatty():
            try:
                input("Press Enter to close this window. ")
            except (EOFError, KeyboardInterrupt):
                pass
    return code


def logged_main(argv):
    """main() with the crash and error log (the launcher's own problems, and its exit code)."""
    if argv[1:] == ["stop"]:
        return main(argv)
    crashlog.start("mfd-start", argv=argv)
    code = 1
    try:
        code = main(argv)
        return code
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        if not isinstance(exc.code, int) and exc.code:
            crashlog.report("error", text=str(exc.code))
        raise
    except Exception as exc:  # noqa: BLE001
        crashlog.report("crash", exc)
        return 1
    finally:
        crashlog.finish(code)


if __name__ == "__main__":
    sys.exit(logged_main(sys.argv))
