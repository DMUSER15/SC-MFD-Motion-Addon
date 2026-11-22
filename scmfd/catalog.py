"""Telemetry item catalog: what each MFD item reads from the stream and how.

Two sources, merged at every start:
  - the bridge's field database: one "raw" item per field (key "ev3.id92", value + unit) and one
    pulse item per event (key "ev3"), made automatically (fielddb.raw_items);
  - your items in mfd_items.json (configurator tab "Telemetry items"): styled items such as the
    3-state gear key. An item points at a database field with "field": "ev3.id92" (event, id,
    unit and label come from the database), or gives "ev" / "id" itself for a field the database
    does not have yet.

Item keys:
  key        unique name used by buttons and display widgets
  field      database key "ev<N>.id<M>"  (or ev + id)
  label, short  captions
  kind       state | number | text | counter | pulse | raw
  transform  mag | x | y | z | abs        (vectors / sign handling)
  scale, offset                            (value = value * scale + offset)
  states     for kind=state: list of {name, min, max, text, glyph, fg, bg, flash, flash_color,
             image, image_mode, frame_ms}  (min inclusive, max exclusive; first match wins)
  debounce_ms  a new state must hold this long before it is shown
  hold_ms    for kind=pulse: how long the "on" state stays after a post
  when       for counter/pulse: {"eq": v} | {"min": v} | {"max": v} on the raw value
  stale_s    no post for this long = no data (use for per-frame fields)
  max_len    for text: longest text kept (default 40)
  fmt, unit, min, max   number formatting and bar / picture range
"""
import json
import math
import re
import os
import shutil

KINDS = ("state", "number", "text", "counter", "pulse", "raw")
NODATA = "nodata"
TEXT_MAX = 40
NUMERIC = ("scale", "offset", "min", "max", "hold_ms", "debounce_ms", "stale_s", "max_len")


class CatalogError(ValueError):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def field_ref(text):
    """'ev3.id92' -> (3, 92), else None."""
    if not isinstance(text, str) or not text.startswith("ev") or ".id" not in text:
        return None
    a, _, b = text[2:].partition(".id")
    return (int(a), int(b)) if a.isdigit() and b.isdigit() else None


FMT_MAX_WIDTH = 64


def fmt_problem(fmt):
    """'' if fmt is a safe number format such as {:.1f}, else the problem (bug fix B7: a huge width ran out
    of memory every frame; attribute access such as {0.__class__} read program internals)."""
    import string
    if not isinstance(fmt, str):
        return "'fmt' must be text such as {:.1f}"
    try:
        parts = list(string.Formatter().parse(fmt))
    except ValueError as exc:
        return "'fmt' %r is not a format (%s)" % (fmt, exc)
    for _text, name, spec, _conv in parts:
        if name is None:
            continue
        if name not in ("", "0"):
            return "'fmt' %r: only {} or {0} fields are allowed (no names, attributes or indexes)" % fmt
        if "{" in (spec or ""):
            return "'fmt' %r: nested fields are not allowed" % fmt
        nums = [int(n) for n in re.findall(r"\d+", spec or "")]
        if any(n > FMT_MAX_WIDTH for n in nums):
            return "'fmt' %r: widths and precisions above %d are not allowed" % (fmt, FMT_MAX_WIDTH)
    return ""


def validate_item(item, problems=None):
    """Raises CatalogError for an item that cannot be used. A number format (fmt) that is not allowed raises
    too, unless problems is a list: then it is reported there and the item is kept (bug fix R1 in 0.4.8:
    0.4.7 refused the whole items file, so run, check and the configurator would not start; format_value
    draws such an item with {:.1f})."""
    if not isinstance(item, dict):
        raise CatalogError("item must be an object")
    key = item.get("key")
    if not isinstance(key, str) or not key.strip():
        raise CatalogError("item needs a non-empty 'key'")
    if item.get("kind") not in KINDS:
        raise CatalogError("%s: kind must be one of %s" % (key, ", ".join(KINDS)))
    if "field" in item and item["field"] not in (None, ""):
        if field_ref(item["field"]) is None:
            raise CatalogError("%s: 'field' must look like ev3.id92" % key)
    elif not _num(item.get("ev")) or not isinstance(item.get("ev"), int):
        raise CatalogError("%s: needs 'field' (ev3.id92) or an integer 'ev'" % key)
    if "id" in item and item["id"] is not None and (not isinstance(item["id"], int) or isinstance(item["id"], bool)):
        raise CatalogError("%s: 'id' must be an integer" % key)
    for k in NUMERIC:
        if k in item and not _num(item[k]):
            raise CatalogError("%s: '%s' must be a number" % (key, k))
    when = item.get("when")
    if when is not None and (not isinstance(when, dict) or not all(_num(v) for v in when.values()) or set(when) - {"eq", "min", "max"}):
        raise CatalogError("%s: 'when' must be {eq|min|max: number}" % key)
    if item["kind"] == "state":
        states = item.get("states")
        if not isinstance(states, list) or not states:
            raise CatalogError("%s: kind=state needs a 'states' list" % key)
        for st in states:
            if not isinstance(st, dict) or not st.get("name"):
                raise CatalogError("%s: every state needs a 'name'" % key)
            for k in ("min", "max"):
                if k in st and not _num(st[k]):
                    raise CatalogError("%s: state %s '%s' must be a number" % (key, st["name"], k))
    if item.get("transform") not in (None, "", "mag", "x", "y", "z", "abs"):
        raise CatalogError("%s: unknown transform %r" % (key, item.get("transform")))
    if "fmt" in item:
        problem = fmt_problem(item["fmt"])
        if problem:
            if problems is None:
                raise CatalogError("%s: %s" % (key, problem))
            problems.append("item %s: %s (shown with {:.1f} until it is changed)" % (key, problem))
    return item


def load_items(path, problems=None):
    """User items (mfd_items.json or the defaults) -> (list, resets). problems: a list for problems that do not
    stop the file from being used (see validate_item)."""
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise CatalogError("%s needs an 'items' list" % path)
    seen = set()
    for item in items:
        validate_item(item, problems)
        if item["key"] in seen:
            raise CatalogError("duplicate key %s" % item["key"])
        seen.add(item["key"])
    resets = data.get("resets", []) if isinstance(data, dict) else []
    return items, resets


def save_items(path, catalog):
    """Writes your items only (never the automatic database items); keeps a .bak."""
    user = catalog.get("user", [])
    for item in user:
        validate_item(item, [])          # a format problem loaded from the file does not block saving (R1)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    from . import fsutil
    fsutil.write_text(path, json.dumps({"version": 2, "items": user}, indent=1, ensure_ascii=False) + "\n")


def build(db, user_items, db_info=None, extra_resets=()):
    """-> (catalog, problems). catalog: items (resolved, yours first, then the database's),
    user (yours as written), resets, db (info)."""
    from . import fielddb
    fields = fielddb.fields_by_key(db) if db else {}
    problems = []
    items = []
    keys = set()
    for orig in user_items:
        item = dict(orig)
        ref = field_ref(item.get("field"))
        if ref:
            item["ev"], item["id"] = ref
            f = fields.get(item["field"])
            if f is None:
                problems.append("item %s: field %s is not in the field database (%s)" % (item["key"], item["field"],
                                (db_info or {}).get("origin", "?")))
            else:
                item.setdefault("label", f.get("label", item["key"]))
                if f.get("unit") and "unit" not in item and item["kind"] in ("number", "raw"):
                    item["unit"] = f["unit"]
                item.setdefault("type", f.get("type"))
        item["origin"] = "user"
        items.append(item)
        keys.add(item["key"])
    for item in (fielddb.raw_items(db) if db else []):
        if item["key"] not in keys:
            items.append(item)
            keys.add(item["key"])
    resets = list((db or {}).get("resets") or []) + list(extra_resets)
    return {"items": items, "user": list(user_items), "resets": resets, "db": dict(db_info or {}), "_db": db,
            "_extra_resets": list(extra_resets),
            "synthetic": list(((db or {}).get("post") or {}).get("synthetic_names") or ["sc_start_selftest"])}, problems


def rebuild(catalog):
    """After your items changed (configurator): the same merge again. -> (catalog, problems)."""
    return build(catalog.get("_db"), catalog["user"], catalog.get("db"), catalog.get("_extra_resets", ()))


def item_from_field(field, key):
    """A new item of yours for a database field: a state item when the field has named values."""
    item = {"key": key, "field": field["key"], "label": field.get("label", key), "short": field.get("short", key[:8].upper())}
    enum = sorted(field.get("enum") or [], key=lambda e: e["value"])
    if enum:
        states = []
        for i, e in enumerate(enum):
            st = {"name": e["name"]}
            if i > 0:
                st["min"] = (enum[i - 1]["value"] + e["value"]) / 2.0
            if i < len(enum) - 1:
                st["max"] = (e["value"] + enum[i + 1]["value"]) / 2.0
            states.append(st)
        item.update(kind="state", states=states)
    elif field.get("type") == "string":
        item["kind"] = "text"
    else:
        item["kind"] = "number"
        if field.get("type") == "xyz":
            item["transform"] = "mag"
        if field.get("range"):
            item["min"], item["max"] = field["range"]
    return item


def by_key(catalog):
    return {item["key"]: item for item in catalog["items"]}


def _clean_number(val):
    try:
        val = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return val if math.isfinite(val) else None


def transform(item, raw):
    """Raw post value -> number, string (text), or tuple (raw vectors). None if unusable."""
    kind = item["kind"]
    if kind == "text" or (kind == "raw" and isinstance(raw, str)):
        if raw is None or isinstance(raw, (dict, list)):
            return None
        return str(raw)[:int(item.get("max_len", TEXT_MAX))]
    scale, offset = float(item.get("scale", 1.0)), float(item.get("offset", 0.0))
    if kind == "raw" and isinstance(raw, (list, tuple)):
        vals = tuple(_clean_number(c) for c in raw[:4])
        if not vals or None in vals:
            return None
        return tuple(v * scale + offset for v in vals)
    tr = item.get("transform")
    if isinstance(raw, (list, tuple)):
        comps = [_clean_number(c) for c in raw[:4]]
        if not comps or None in comps:
            return None
        if tr in ("x", "y", "z"):
            idx = "xyz".index(tr)
            if idx >= len(comps):
                return None
            val = comps[idx]
        else:
            val = math.sqrt(sum(c * c for c in comps))
    else:
        val = _clean_number(raw)
        if val is None:
            return None
        if tr in ("abs", "mag"):
            val = abs(val)
    val = val * scale + offset
    return val if math.isfinite(val) else None


def scalar(value):
    """A number for comparisons and value-driven pictures: vectors -> magnitude, text -> None."""
    if isinstance(value, (list, tuple)):
        return math.sqrt(sum(c * c for c in value))
    return value if isinstance(value, (int, float)) else None


def match_when(item, raw):
    cond = item.get("when")
    if not cond:
        return True
    if isinstance(raw, (list, tuple)):
        comps = [_clean_number(c) for c in raw[:4]]
        if None in comps:
            return False
        val = math.sqrt(sum(c * c for c in comps))
    else:
        val = _clean_number(raw)
        if val is None:
            return False
    if "eq" in cond and val != float(cond["eq"]):
        return False
    if "min" in cond and val < float(cond["min"]):
        return False
    if "max" in cond and val >= float(cond["max"]):
        return False
    return True


def state_of(item, value):
    """Name of the state a numeric value falls in (kind=state), else NODATA."""
    value = scalar(value)
    if value is None:
        return NODATA
    for st in item.get("states", []):
        if "min" in st and value < float(st["min"]):
            continue
        if "max" in st and value >= float(st["max"]):
            continue
        return st["name"]
    return NODATA


def state_names(item):
    """States a button for this item can show (always ends with nodata)."""
    if item is None:
        return ["static"]
    kind = item["kind"]
    if kind == "state":
        names = [st["name"] for st in item["states"]]
    elif kind == "pulse":
        names = ["off", "on"]
    else:
        names = ["value"]
    return names + [NODATA]


def fmt_number(x):
    if x == int(x) and abs(x) < 1e9:
        return str(int(x))
    if abs(x) >= 100:
        return "%.1f" % x
    if abs(x) >= 1:
        return "%.2f" % x
    return "%.4g" % x


def enum_name(item, value):
    for e in item.get("enum") or []:
        if isinstance(value, (int, float)) and abs(value - float(e["value"])) < 1e-6:
            return e["name"]
    return None


def format_value(item, value):
    if value is None:
        return "---"
    kind = item["kind"]
    if kind == "text" or isinstance(value, str):
        return str(value)
    if kind == "counter":
        return str(int(value))
    if kind == "raw":
        if isinstance(value, tuple):
            return " / ".join(fmt_number(v) for v in value)
        name = enum_name(item, value)
        return fmt_number(value) + ((" " + name) if name else "")
    fmt = item.get("fmt", "{:.1f}")
    if fmt_problem(fmt):
        fmt = "{:.1f}"
    try:
        return fmt.format(value)
    except Exception:  # noqa: BLE001  a bad format must never stop a frame (B7)
        try:
            return "%.1f" % value
        except (TypeError, ValueError):
            return str(value)
