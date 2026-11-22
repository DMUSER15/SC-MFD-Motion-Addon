"""Everything the MFD knows about the SC motion bridge, in one place (contract v1, contract/CONTRACT.md).

The MFD never imports bridge code here; it only reads files. The one exception is compat mode
(sc_mfd_start.py + compat/sc_mfd_tee.py), used until the bridge implements taps.
"""
import json
import os

from . import paths

CONTRACTS = (1,)                 # contract versions this MFD understands
BRIDGE_PORTS = (61700, 61701, 61702, 61703, 61709, 61710, 30777)   # 61703/61709/61710: developer watcher + probe control
TAP_RANGES = ((61704, 61708), (61720, 61739))
TAP_NAME = "mfd"


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _is_repo(path):
    return bool(path) and os.path.isfile(os.path.join(path, "scripts", "lm_simhub4t.py"))


def locate():
    """-> dict: repo (or None), how, launcher, tee, install (Windows runtime folder or None)."""
    found = {"repo": None, "how": "not found", "launcher": None, "tee": None, "install": None}
    home = os.path.expanduser("~")
    cands = []
    if os.environ.get("SC_BRIDGE_DIR"):
        cands.append((os.environ["SC_BRIDGE_DIR"], "env SC_BRIDGE_DIR"))
    saved = (_read_json(os.path.join(paths.bridge_config_dir(), "config.json")) or {})
    if isinstance(saved, dict) and saved.get("repo"):
        cands.append((saved["repo"], "bridge config.json repo"))
    if not paths.WIN:
        link = os.path.join(home, "sc_start.py")
        if os.path.exists(link):
            cands.append((os.path.dirname(os.path.dirname(os.path.realpath(link))), "~/sc_start.py link"))
    for path, how in cands:
        if _is_repo(path):
            found.update(repo=os.path.abspath(path), how=how)
            break
    if paths.WIN:
        install = os.environ.get("SC_SCM_INSTALL_DIR", os.path.join(home, "sc-motion"))
        if os.path.isfile(os.path.join(install, "sc_start_win.py")):
            found["install"] = install
            found["launcher"] = os.path.join(install, "sc_start_win.py")
            found["tee"] = os.path.join(install, "lm_simhub4t.py")
            if found["how"] == "not found":
                found["how"] = "Windows install folder"
    elif found["repo"]:
        found["launcher"] = os.path.join(found["repo"], "scripts", "sc_start.py")
        found["tee"] = os.path.join(home, "lm_simhub4t.py") if os.path.exists(os.path.join(home, "lm_simhub4t.py")) \
            else os.path.join(found["repo"], "scripts", "lm_simhub4t.py")
    return found


def db_candidates(where=None):
    where = where or locate()
    out = []
    if os.environ.get("SC_FIELDS_DB"):
        out.append((os.environ["SC_FIELDS_DB"], "env SC_FIELDS_DB"))
    for base in (where.get("repo"), where.get("install")):
        if base:
            out.append((os.path.join(base, "telemetry", "sc_fields.json"), "bridge"))
    out.append((paths.fallback_db_file(), "fallback"))
    return out


def taps_supported(db):
    taps = (db or {}).get("taps") or {}
    return bool(taps.get("supported"))


def mode(db):
    """'taps' when the bridge sends the MFD its own copy, else 'compat' (the MFD tee)."""
    return "taps" if taps_supported(db) else "compat"


def tap_file():
    return os.path.join(paths.bridge_config_dir(), "taps.d", TAP_NAME + ".json")


def tap_record(port, run=None):
    rec = {"name": TAP_NAME, "port": int(port), "enabled": True}
    if run:
        rec["run"] = list(run)
    return rec


def port_problem(port, db=None):
    """'' if port is usable for the MFD's telemetry, else why not."""
    try:
        port = int(port)
    except (TypeError, ValueError):
        return "port must be a number"
    if port in BRIDGE_PORTS:
        return "port %d belongs to the bridge" % port
    if not 1024 <= port <= 65535:
        return "port must be 1024-65535"
    ranges = tap_ranges(db)
    if taps_supported(db) and not any(lo <= port <= hi for lo, hi in ranges):
        return "port %d is outside the bridge's add-on ports %s" % (port, ", ".join("%d-%d" % r for r in ranges))
    return ""


def tap_ranges(db):
    """The add-on port ranges the bridge announces (contract: list of [lo, hi]), else the defaults."""
    got = ((db or {}).get("taps") or {}).get("ports")
    try:
        ranges = tuple((int(lo), int(hi)) for lo, hi in got)
        return ranges or TAP_RANGES
    except (TypeError, ValueError):
        return TAP_RANGES
