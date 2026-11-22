"""Find the running MFD (`sc_mfd.py run`) and ask it to restart its surfaces in place."""
import os
import signal
import sys


def running(exclude_self=True):
    """-> pids of every running `sc_mfd.py run` (Linux /proc; elsewhere [])."""
    pids = []
    try:
        names = os.listdir("/proc")
    except OSError:
        return pids
    for name in names:
        if not name.isdigit() or (exclude_self and int(name) == os.getpid()):
            continue
        try:
            if hasattr(os, "getuid") and os.stat("/proc/%s" % name).st_uid != os.getuid():
                continue                       # another user's MFD is not ours to restart (bug fix L7)
            with open("/proc/%s/cmdline" % name, "rb") as fh:
                args = fh.read().split(b"\0")
        except OSError:
            continue
        mains = [i for i, a in enumerate(args) if a.endswith(b"sc_mfd.py")]
        # the interpreter itself, not a wrapper (timeout, a shell) that has the same words in its command
        if mains and mains[0] >= 1 and os.path.basename(args[0]).startswith(b"python") \
                and b"run" in args[mains[0] + 1:]:
            pids.append(int(name))
    return pids


def restart():
    """SIGHUP every running MFD: it reads its settings again and restarts its surfaces in the same
    process (telemetry port, key output and the bridge are not touched). -> (pids, problem)."""
    if not hasattr(signal, "SIGHUP") or sys.platform.startswith("win"):
        return [], "restart in place is not available on Windows: stop and start the MFD"
    pids = running()
    if not pids:
        return [], "no running MFD found"
    done, problems = [], []
    for pid in pids:                            # one that fails does not stop the others (L7)
        try:
            os.kill(pid, signal.SIGHUP)
            done.append(pid)
        except OSError as exc:
            problems.append("cannot signal pid %d (%s)" % (pid, exc))
    return done, "; ".join(problems)
