"""The ship database that ships with the MFD, and merging it into your own copy (0.4.9).

The maintainer makes config/sc_mfd_shipdb.json with tools/sc_shipdb_update.py (the only program that
asks the wiki API, once per game patch) and commits it; it comes with every MFD release. Nothing here
goes online.

  sc_mfd.py shipdb                    which copy the MFD uses, how old each one is
  sc_mfd.py shipdb install            merge the bundled database into yours (backup first)
  sc_mfd.py shipdb install --replace  take the bundled one as it is (your file is backed up)

What a merge keeps of yours: the "mfd" section (default / wireframe styles, effects, alarms), each
ship's own "style", a telemetry_key with telemetry_key_locked, a wireframe with wireframe_locked,
entries marked "locked": true (weapons, turrets, utility, vtol, access) and locked landing gear,
your own match_patterns and notes, and ships that are only in your file (made by hand).
Everything else (new ships, mounts, sizes) comes from the bundled database.
"""
import copy
import glob
import json
import os
import time

from . import fsutil, ships

LIST_KEYS = ("weapons", "turrets", "utility", "vtol")
BACKUPS_KEPT = 3


class ShipDbInstallError(Exception):
    pass


def read(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        db = json.load(fh)
    if not isinstance(db, dict) or not isinstance(db.get("ships"), list):
        raise ShipDbInstallError("%s is not a ship database (no 'ships' list)" % path)
    return db


def _merge_locked(old, new):
    """Locked entries of yours first; fresh entries for every other port (same rule as the updater)."""
    locked = [e for e in (old or []) if isinstance(e, dict) and e.get("locked")]
    taken = {e.get("port") for e in locked if e.get("port")}
    return locked + [e for e in (new or []) if not (isinstance(e, dict) and e.get("port") in taken)]


def _key(s):
    for k in ("class_name", "telemetry_key"):
        v = s.get(k)
        if isinstance(v, str) and v.strip():
            return k, v.strip().lower()
    v = s.get("name")
    return ("name", v.strip().lower()) if isinstance(v, str) and v.strip() else (None, None)


def merge(bundled, mine):
    """-> (merged db, report dict). Neither input is changed."""
    out = copy.deepcopy(bundled)
    if isinstance(mine.get("mfd"), dict):
        out["mfd"] = copy.deepcopy(mine["mfd"])
    index = {}
    for s in mine.get("ships", []):
        if isinstance(s, dict):
            k = _key(s)
            if k[0]:
                index.setdefault(k, s)
                if k[0] == "class_name" and isinstance(s.get("telemetry_key"), str):
                    index.setdefault(("telemetry_key", s["telemetry_key"].strip().lower()), s)
    used = set()
    rep = {"ships": 0, "matched": 0, "styles_kept": 0, "locked_kept": 0, "added": 0, "kept_only_yours": 0}
    for r in out["ships"]:
        if not isinstance(r, dict):
            continue
        rep["ships"] += 1
        u = None
        for k in (_key(r), ("telemetry_key", str(r.get("telemetry_key") or "").strip().lower()),
                  ("name", str(r.get("name") or "").strip().lower())):
            cand = index.get(k)
            if cand is not None and id(cand) not in used:
                u = cand
                break
        if u is None:
            rep["added"] += 1
            continue
        used.add(id(u))
        rep["matched"] += 1
        if "style" in u:
            r["style"] = copy.deepcopy(u["style"])
            rep["styles_kept"] += 1
        if u.get("telemetry_key_locked") and u.get("telemetry_key"):
            r["telemetry_key"], r["telemetry_key_locked"] = u["telemetry_key"], True
            rep["locked_kept"] += 1
        if u.get("wireframe_locked") and u.get("wireframe"):
            r["wireframe"], r["wireframe_locked"] = u["wireframe"], True
            rep["locked_kept"] += 1
        for key in LIST_KEYS:
            if any(isinstance(e, dict) and e.get("locked") for e in (u.get(key) or [])):
                r[key] = _merge_locked(u.get(key), r.get(key))
                rep["locked_kept"] += 1
        if isinstance(u.get("landing_gear"), dict) and u["landing_gear"].get("locked"):
            r["landing_gear"] = copy.deepcopy(u["landing_gear"])
            rep["locked_kept"] += 1
        if isinstance(u.get("access"), dict):
            acc = dict(r.get("access") or {})
            for kind, entries in u["access"].items():
                if any(isinstance(e, dict) and e.get("locked") for e in (entries or [])):
                    acc[kind] = _merge_locked(entries, acc.get(kind))
                    rep["locked_kept"] += 1
            if acc:
                r["access"] = acc
        mp = [p for p in (u.get("match_patterns") or []) if isinstance(p, str)]
        if mp:
            r["match_patterns"] = sorted(set(mp) | set(p for p in (r.get("match_patterns") or []) if isinstance(p, str)))
        note = u.get("notes")
        if isinstance(note, str) and note and not note.startswith("added by script") and note != r.get("notes"):
            r["notes"] = note
    for s in mine.get("ships", []):
        if isinstance(s, dict) and id(s) not in used and _key(s)[0]:
            out["ships"].append(copy.deepcopy(s))
            rep["kept_only_yours"] += 1
    return out, rep


def backup(path):
    """Timestamped copy next to the file; the newest BACKUPS_KEPT are kept. -> the backup path."""
    import shutil
    dst = "%s.%s.bak" % (path, time.strftime("%Y%m%d-%H%M%S"))
    n = 1
    while os.path.exists(dst):
        n += 1
        dst = "%s.%s-%d.bak" % (path, time.strftime("%Y%m%d-%H%M%S"), n)
    shutil.copy2(path, dst)
    for old in sorted(glob.glob(glob.escape(path) + ".*.bak"))[:-BACKUPS_KEPT]:
        try:
            os.remove(old)
        except OSError:
            pass
    return dst


def install(config=None, replace=False, bundled_path=None):
    """Merge (or with replace: copy) the bundled ship database into the user's file. -> (path, report, backup)."""
    src = bundled_path or ships.BUNDLED_DB_FILE
    if not os.path.isfile(src):
        raise ShipDbInstallError("this MFD release has no ship database (%s is missing); ask the maintainer, or keep "
                                 "using your own copy" % src)
    bundled = read(src)
    dst = ships.user_db_path(config)
    saved = None
    if os.path.exists(dst):
        try:
            mine = read(dst)
        except (OSError, ValueError, ShipDbInstallError) as exc:
            if not replace:
                raise ShipDbInstallError("your ship database %s cannot be read (%s): fix it, or use --replace "
                                         "(a backup is kept)" % (dst, exc))
            mine = {"ships": []}
        saved = backup(dst)
    else:
        mine = {"ships": []}
    if replace:
        out, rep = copy.deepcopy(bundled), {"ships": len(bundled["ships"]), "replaced": True}
    else:
        out, rep = merge(bundled, mine)
    fsutil.write_text(dst, json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return dst, rep, saved


def describe(path):
    """'<n> ships, generated <date> (<game version>)' for a file, or why it cannot be read."""
    if not os.path.exists(path):
        return "none"
    try:
        db = read(path)
    except (OSError, ValueError, ShipDbInstallError) as exc:
        return "cannot be read (%s)" % exc
    gen = db.get("generated") if isinstance(db.get("generated"), dict) else {}
    when = gen.get("at") or time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path))) + " (file time)"
    return "%d ships, generated %s%s" % (len(db["ships"]), when,
                                       (" from %s" % gen["game_version"]) if gen.get("game_version") else "")


def generated_at(path):
    try:
        gen = read(path).get("generated") or {}
        return gen.get("at") if isinstance(gen, dict) else None
    except (OSError, ValueError, ShipDbInstallError):
        return None


def status_lines(config=None):
    mine, bundled, used = ships.user_db_path(config), ships.BUNDLED_DB_FILE, ships.default_db_path(config)
    lines = ["ship database the MFD uses: %s%s" % (used, " (the one that comes with the MFD)" if used == bundled else ""),
             "  yours          : %s: %s" % (mine, describe(mine)),
             "  with the MFD   : %s: %s" % (bundled, describe(bundled))]
    a, b = generated_at(mine), generated_at(bundled)
    if os.path.exists(mine) and b and (not a or b > a):
        lines.append("  the MFD's copy is newer: python3 sc_mfd.py shipdb install  (merges; your styles and locked edits stay)")
    return lines
