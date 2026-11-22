#!/usr/bin/env python3
"""sc_mfd_tee.py - COMPAT MODE ONLY: the bridge's tee with one extra copy of the telemetry for the MFD.

Used until the bridge sends add-on copies itself (contract v1 section 3, "taps"); then this file
is not used at all. The MFD launcher starts it as  python -u -msc_mfd_tee <lm_simhub4t.py> print
(module form, with this folder on PYTHONPATH), so the bridge's own launcher sees the program
lm_simhub4t.py and its leftover check and `stop` find it (review B2).

    capture server -> UDP 61700 -> [lm_simhub4t.py tee + bridge, run unchanged inside this process]
                                     |-> UDP 61702 -> lm_simhub4 bridge -> 30777   (as before)
                                     |-> UDP 61701 -> SimHub plugin "SC Haptics"   (as before)
                                     '-> UDP 61704 -> SC MFD (127.0.0.1 only, fire-and-forget)

lm_simhub4t.py is imported, not edited or copied: its own loop does the forwarding to the bridge
and the plugin. This file only wraps the socket that loop reads from, so that every datagram is
also sent to the MFD port. If nothing listens there, or the send fails, the datagram is dropped
and counted; the bridge and plugin copies do not depend on it.

It only runs with a tee file it knows (sha256 below, line endings ignored). With any other
version it stops with exit code 3 before anything is started, and the MFD launcher then starts
the normal tee instead (motion as usual, MFD without live data).

  python3 sc_mfd_tee.py check /path/to/lm_simhub4t.py     exit 0 = this tee file is supported
  python3 -msc_mfd_tee /path/to/lm_simhub4t.py [print]    run (same arguments as lm_simhub4t.py)

Env: SC_MFD_PORT (61704). All lm_simhub4t / lm_simhub4 / lm_simhub3 variables apply unchanged.
A NEW PROCESS IN THE MOTION PATH: first run with the first-run procedure (nobody in the rig).
"""
import hashlib
import importlib
import os
import socket
import sys

HOST = "127.0.0.1"
RESERVED = (30777, 61703, 61709, 61710)     # SimHub + the bridge's developer watcher / probe control


def mfd_port():
    """-> (port, problem)."""
    text = os.environ.get("SC_MFD_PORT", "61704").strip()
    if not text.isdigit() or not 1024 <= int(text) <= 65535:
        return None, "SC_MFD_PORT %r is not a port number (1024-65535)" % text
    return int(text), ""
# tee files this wrapper was tested with: name -> sha256 of the file with LF line endings
KNOWN = {
    "lm_simhub4t.py": ("43433c20b340a13a9053b2706226bccb5bb4f5a784f137fe5e5016a44a9dc307",),
}
stats = {"mfd": 0, "mfd_err": 0}


def file_sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read().replace(b"\r\n", b"\n")).hexdigest()


def check(path):
    """-> (ok, text)"""
    real = os.path.realpath(path)
    name = os.path.basename(real)
    if not os.path.isfile(real):
        return False, "no such file: %s" % path
    if name not in KNOWN:
        return False, "%s is not a tee this wrapper supports (%s)" % (name, ", ".join(sorted(KNOWN)))
    digest = file_sha(real)
    if digest not in KNOWN[name]:
        return False, "%s has changed (sha256 %s...); this MFD tee was not tested with it" % (name, digest[:12])
    return True, "%s supported (sha256 %s...)" % (name, digest[:12])


class TapSocket:
    """The tee's receive socket, plus a copy of every datagram to the MFD."""

    def __init__(self, rx, port):
        self._rx = rx
        self._dst = (HOST, port)
        self._tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._tx.setblocking(False)

    def recvfrom(self, size):
        data, addr = self._rx.recvfrom(size)
        try:
            self._tx.sendto(data, self._dst)
            stats["mfd"] += 1
        except OSError:
            stats["mfd_err"] += 1
        return data, addr

    def __getattr__(self, name):
        return getattr(self._rx, name)


def main(argv):
    if len(argv) >= 2 and argv[1] == "check":
        if len(argv) != 3:
            print(__doc__)
            return 1
        ok, text = check(argv[2])
        print(text)
        return 0 if ok else 3
    if len(argv) < 2 or argv[1].startswith("-"):
        print(__doc__)
        return 1
    ok, text = check(argv[1])
    if not ok:
        print("mfd tee: REFUSED: " + text, flush=True)
        return 3
    port, problem = mfd_port()
    if problem:
        print("mfd tee: REFUSED: " + problem, flush=True)
        return 3
    real = os.path.realpath(argv[1])
    sys.path.insert(0, os.path.dirname(real))
    tee = importlib.import_module(os.path.splitext(os.path.basename(real))[0])
    if port in (tee.TEE_IN, tee.TEE_BRIDGE, tee.TEE_PLUGIN) + RESERVED:
        print("mfd tee: REFUSED: SC_MFD_PORT %d is one of the bridge's ports" % port, flush=True)
        return 3
    original = tee.tee_loop

    def tee_loop(rx):
        return original(TapSocket(rx, port))

    tee.tee_loop = tee_loop
    print("mfd tee: %s; extra copy -> UDP %s:%d" % (text, HOST, port), flush=True)
    sys.argv = [real] + argv[2:]
    tee.main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
