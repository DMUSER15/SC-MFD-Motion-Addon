"""The bridge's field database (contract v1 section 2): loading, checking, and the automatic raw items.

Every field in the database becomes a "raw" item (key "ev3.id92") that shows the value with its unit,
and every event an "ev3" pulse item, so new telemetry appears in the MFD at the next start without any
MFD change. Styled items (gear icons, counters ...) live in mfd_items.json and point at a database
field with "field": "ev3.id92".
"""
import os

from . import bridge

TYPES = ("int", "float", "xyz", "string")
CONFIDENCE = ("Observed", "Probable", "Inferred", "Unknown")


class DbError(ValueError):
    pass


def check(db):
    """-> list of problems (non-fatal). Raises DbError when the file cannot be used at all."""
    if not isinstance(db, dict) or db.get("schema") != "sc-telemetry-fields":
        raise DbError("not a field database (schema must be sc-telemetry-fields)")
    if db.get("contract") not in bridge.CONTRACTS:
        raise DbError("contract %r not supported by this MFD (supports %s)" % (db.get("contract"), bridge.CONTRACTS))
    if not isinstance(db.get("events"), list) or not isinstance(db.get("fields"), list):
        raise DbError("events and fields must be lists")
    problems = []
    evs = set()
    for e in db["events"]:
        if not isinstance(e, dict) or not isinstance(e.get("ev"), int) or isinstance(e.get("ev"), bool):
            raise DbError("every event needs an integer 'ev'")
        if e["ev"] in evs:
            problems.append("event %d listed twice" % e["ev"])
        evs.add(e["ev"])
    keys = set()
    for f in db["fields"]:
        if not isinstance(f, dict) or not all(isinstance(f.get(k), int) and not isinstance(f.get(k), bool) for k in ("ev", "id")):
            raise DbError("every field needs integer 'ev' and 'id'")
        key = f.get("key") or "ev%d.id%d" % (f["ev"], f["id"])
        if key != "ev%d.id%d" % (f["ev"], f["id"]):
            problems.append("field %s: key must be ev%d.id%d" % (key, f["ev"], f["id"]))
        if key in keys:
            problems.append("field %s listed twice" % key)
        keys.add(key)
        if f.get("type") not in TYPES:
            problems.append("field %s: unknown type %r" % (key, f.get("type")))
        if f["ev"] not in evs:
            problems.append("field %s: event %d is not in the events list" % (key, f["ev"]))
        for e in f.get("enum") or []:
            if not isinstance(e, dict) or not isinstance(e.get("value"), (int, float)) or not e.get("name"):
                problems.append("field %s: enum entries need a number 'value' and a 'name'" % key)
                break
    return problems


def load(where=None):
    """-> (db, info, problems). info: path, origin (env | bridge | fallback), db_version.
    A bridge database that cannot be used is reported and the fallback copy is used instead."""
    problems = []
    for path, origin in bridge.db_candidates(where):
        if not os.path.isfile(path):
            continue
        db = bridge._read_json(path)
        try:
            if db is None:
                raise DbError("not valid JSON")
            problems += ["field database: " + p for p in check(db)]
        except DbError as exc:
            problems.append("field database %s (%s) not used: %s" % (path, origin, exc))
            continue
        info = {"path": path, "origin": origin, "db_version": str(db.get("db_version", "?")), "mode": bridge.mode(db),
                "taps": db.get("taps") or {}}
        return db, info, problems
    raise DbError("no usable field database (the fallback copy %s is missing or broken)" % bridge.paths.fallback_db_file())


def fields_by_key(db):
    return {f.get("key") or "ev%d.id%d" % (f["ev"], f["id"]): f for f in db.get("fields", [])}


def events_by_ev(db):
    return {e["ev"]: e for e in db.get("events", [])}


def raw_items(db):
    """One raw item per field and one pulse item per event."""
    out = []
    evs = events_by_ev(db)
    for e in db.get("events", []):
        out.append({"key": "ev%d" % e["ev"], "label": "%s (event)" % e.get("label", e["ev"]), "short": "EV%d" % e["ev"],
                    "ev": e["ev"], "kind": "pulse", "hold_ms": 1500, "origin": "db",
                    "confidence": e.get("confidence", "Observed")})
    for key, f in fields_by_key(db).items():
        item = {"key": key, "label": f.get("label") or key, "short": f.get("short") or key, "ev": f["ev"], "id": f["id"],
                "kind": "raw", "unit": f.get("unit", ""), "type": f.get("type", "float"), "origin": "db",
                "confidence": f.get("confidence", "Observed")}
        if f.get("range") and len(f["range"]) == 2:
            item["min"], item["max"] = f["range"]
        if f.get("enum"):
            item["enum"] = f["enum"]
        if (evs.get(f["ev"]) or {}).get("rate") == "frame":
            item["stale_s"] = 2
        out.append(item)
    return out
