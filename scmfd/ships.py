"""Ship view: the current ship (telemetry ev1 id30) as a generic 2D / 2.5D wireframe with its mounts,
live gear / VTOL / weapon states, shield-hit arcs by side, and flashing alarms.

Data
  Ship database  sc_mfd_shipdb.json (tools/sc_shipdb_update.py, the web configurator saves into it):
                 ships[] (name, class_name / telemetry_key / match_patterns, wireframe, length_m, width_m,
                 weapons, turrets, utility, vtol, landing_gear, access, style, placement_locked) and an
                 "mfd" section: default_style, wireframe_styles{id: diffs}, effects, wireframes (optional).
                 Setting "ships_db" in mfd.json; default <config folder>/sc_mfd_shipdb.json. Reloaded when
                 the file changes.
  Wireframes     the database's mfd.wireframes, else config/sc_wireframes.json (28 generic outlines).
  Style          default_style <- wireframe_styles[wireframe] <- ship["style"]  (view mode top | 25d per model).
A ship that is not in the database gets an outline guessed from its name (no mounts except gear).

View settings (a view with "type": "ship" in mfd.json):
  ship_item "ship", gear_item "gear", vtol_item "vtol", firing_items ["shots", "ev13.id42"],
  weapon_idle "armed" | "off" (colour of weapons that are not firing; no telemetry says "armed"),
  show_name true, effects true, mode "" (empty = the ship's saved view; "top" or "25d" forces one).

Effects (database mfd.effects, missing keys from DEFAULT_EFFECTS):
  shields  hit_item (pulse) + bearing_item (radians, ev7 id42) + strength_item (ev4 id53); the side is the
           nearest of "bearings" (front / right / rear / left: observed values, until the bearing test M9).
  alarms   list, first active one shown: {name, label, color, flash_hz, item, enabled, hold_ms} plus a trigger:
           pulse items fire on a post; "rise": true fires when the value goes up; "min": fires at or above it.
"""
import copy
import fnmatch
import json
import math
import os
import re
import time
from collections import OrderedDict

from . import catalog as cat, paths

WIREFRAMES_FILE = os.path.join(paths.DEFAULT_DIR, "sc_wireframes.json")
DB_NAME = "sc_mfd_shipdb.json"
# The ship database that ships with the MFD (0.4.9): made by the maintainer with tools/sc_shipdb_update.py and
# committed to the repository, so no MFD user ever queries the wiki. `sc_mfd.py shipdb install` merges it
# into the user's own copy (styles and locked edits kept); with no copy of their own the MFD reads it directly.
BUNDLED_DB_FILE = os.path.join(paths.DEFAULT_DIR, DB_NAME)
QUADRANTS = ("front", "right", "rear", "left")
DEFAULT_EFFECTS = {
    "shields": {"enabled": True, "color": "#2E8BC0", "hit_color": "#FF5A4F", "idle_opacity": 0.35, "width": 0.035,
                "radius": 0.47, "decay_ms": 900, "hit_item": "shield_hit", "bearing_item": "ev7.id42",
                "strength_item": "ev4.id53", "bearings": {"front": 0.6, "right": 2.3, "rear": 3.14, "left": -2.75}},
    "alarms": [
        {"name": "hit", "label": "SHIELD HIT", "color": "#FF5A4F", "flash_hz": 3, "item": "shield_hit", "hold_ms": 700, "enabled": True},
        {"name": "hull", "label": "HULL HIT", "color": "#FF2D2D", "flash_hz": 4, "item": "hull_damage", "rise": True, "hold_ms": 1500, "enabled": True},
        {"name": "collision", "label": "COLLISION", "color": "#FFB000", "flash_hz": 5, "item": "g_load", "min": 30.0, "hold_ms": 1500,
         "enabled": True, "note": "30 G: recorded impacts 90-378 G, refuel couplings 12-17 G (session 33); adjust after a bump test (M14)"},
        {"name": "fire", "label": "FIRE", "color": "#FF7A00", "flash_hz": 2, "item": "", "hold_ms": 1500, "enabled": False,
         "note": "no fire telemetry found yet"},
    ],
}
VIEW_DEFAULTS = {"ship_item": "ship", "gear_item": "gear", "vtol_item": "vtol", "firing_items": ["shots", "ev13.id42"],
                 "weapon_idle": "armed", "show_name": True, "effects": True, "mode": ""}
FIRING_S = 0.35
GUESS_RULES = [  # same order as tools/sc_shipdb_update.py, on the name with _ as spaces
    (r"ATLS|Power ?Suit", "power_suit"), (r"Blade|Glaive|Scythe|Stinger", "vanduul_crescent"),
    (r"Khartu|San.?tok|Defender|Prowler", "xian_banu_organic"), (r"Syulen|Hyun|Railen|Tyilui", "gatac_flowing"),
    (r"\bX1\b|Nox|Pulse|Dragonfly|HoverQuad", "hoverbike"), (r"Fury|P-?52|P-?72|85X|Pitbull|MPUV", "snub_pod"),
    (r"Scorpius|Ares", "wide_span_fighter"),
    (r"Hornet|Lightning|Hurricane|Buccaneer|Wolf|Meteor|Marauder|Basher|Stingray", "straight_wing_fighter"),
    (r"Gladius|Sabre|Arrow|Talon|Eclipse|Gladiator|Hawk", "delta_fighter"),
    (r"Aurora|\b1[023]\d[iac]\b|Herald|Mantis|Guardian", "slender_light_plane"),
    (r"Mustang|Avenger|\b3\d\d[ipar]\b|Razor|M50|M80", "compact_plane"),
    (r"Prospector|Golem|Vulture|Fortune|Salvation", "mining_salvage_arms"),
    (r"Cutter|Pisces|Intrepid|Skylark|Terrapin|SRV", "shuttle_pod"), (r"Vanguard", "twin_boom"),
    (r"Redeemer|Retaliator|Valkyrie|Paladin|Asgard", "long_gunship"), (r"Spirit|Corsair", "broad_multirole"),
    (r"Reliant", "rotating_wing"), (r"Cutlass|Freelancer|Zeus|Nomad|MOLE|MOTH|Shiv|Starlite|Clipper", "medium_freighter"),
    (r"Hull ?[ABC]|Caterpillar|Ironclad", "spine_hauler"), (r"RAFT|Starlancer", "block_freighter"),
    (r"Starfarer", "starfarer_tanker"), (r"Hercules|Galaxy|Liberator|Mercury|Apollo|Hermes", "wide_body_transport"),
    (r"400i|600i|Carrack|Constellation|Tiburon", "sleek_explorer"), (r"Reclaimer", "salvage_capital"),
    (r"890", "luxury_yacht"), (r"Idris|Javelin|Polaris|Perseus|Hammerhead|Mauler", "warship_capital"),
    (r"Cyclone|Ursa|STV|UTV|PTV|Mule|ROC|Lynx|CSV", "light_ground"),
    (r"Ballista|Nova|Centurion|Spartan|Storm|MTC|MDC", "heavy_ground"),
]


class ShipDbError(ValueError):
    pass


def merge(a, b):
    out = copy.deepcopy(a if a is not None else {})
    for k, v in (b or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _clean(value, base):
    """value with every entry that does not have the type of the built-in default replaced by the default
    (a damaged or hand-edited ship database must not stop the picture). Keys the default does not have are kept."""
    if isinstance(base, dict):
        value = value if isinstance(value, dict) else {}
        out = dict(value)
        for k, b in base.items():
            out[k] = _clean(value.get(k, b), b)
        return out
    if isinstance(base, bool):
        return value if isinstance(value, bool) else base
    if isinstance(base, (int, float)):
        return value if _num(value) else base
    if isinstance(base, str):
        return value if isinstance(value, str) else base
    return value


def clean_style(style):
    return _clean(style if isinstance(style, dict) else {}, load_wireframes()["default_style"])


def _list(v):
    return v if isinstance(v, list) else []


def _point(p):
    return isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[0]) and _num(p[1])


def _point3(p):
    return isinstance(p, (list, tuple)) and len(p) >= 3 and all(_num(c) for c in p[:3])


def wireframe_ok(wf):
    """True if a wireframe can be drawn: parts with an outline of at least 3 finite [x, y] points,
    and (if present) details as lines of [x, y, z] points and gear as [x, y] points."""
    if not isinstance(wf, dict) or not isinstance(wf.get("parts"), list) or not wf["parts"]:
        return False
    for part in wf["parts"]:
        if not isinstance(part, dict) or not isinstance(part.get("outline"), list) or len(part["outline"]) < 3:
            return False
        if not all(_point(q) for q in part["outline"]):
            return False
        if any(k in part and not _num(part[k]) for k in ("z_top", "z_bottom")):
            return False
    for key, ok in (("details", lambda line: isinstance(line, list) and all(_point3(q) for q in line)), ("gear", _point)):
        if key in wf and not (isinstance(wf[key], list) and all(ok(x) for x in wf[key])):
            return False
    return True


def user_db_path(config=None):
    """Where the user's own ship database is (or goes): the path in the settings, else the config folder."""
    path = (config or {}).get("ships_db") or ""
    path = path.strip() if isinstance(path, str) else ""     # a number as ships_db (N3 in 0.4.8)
    return os.path.expanduser(path) if path else os.path.join(paths.config_dir(), DB_NAME)


def default_db_path(config=None):
    """The ship database the MFD reads: the user's own copy, else the one that ships with the MFD (0.4.9)."""
    own = user_db_path(config)
    chosen = isinstance((config or {}).get("ships_db"), str) and (config or {}).get("ships_db").strip()
    if chosen or os.path.exists(own) or not os.path.exists(BUNDLED_DB_FILE):
        return own                       # a path chosen in the settings is used (and reported) even if missing
    return BUNDLED_DB_FILE


def read_wireframes(path=WIREFRAMES_FILE):
    """The wireframe file, read and checked now. Raises OSError / ValueError / ShipDbError."""
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("wireframes"), dict) \
            or not isinstance(data.get("default_style"), dict):
        raise ShipDbError("%s is not a wireframe file (needs wireframes and default_style)" % path)
    return data


# Used when config/sc_wireframes.json is missing or broken (bug fix B6: every ship frame raised and the
# MFD stopped after 50 frames). One plain outline; the problem is reported once by the ship view.
FALLBACK_WIREFRAMES = {
    "default_style": {"line_width": 3, "line_color": "#35E0C2", "line_opacity": 1.0, "detail_width_ratio": 0.55,
                      "detail_opacity": 0.8, "fill_color": "#35E0C2", "fill_opacity": 0.0, "background": "#06131A",
                      "background_opacity": 1.0, "icon_size": 0.08, "icon_outline": "#06131A",
                      "icon_colors": {"off": "#5F6B73", "armed": "#F5B83D", "firing": "#F05252", "gear_down": "#4ADE80",
                                      "gear_moving": "#F5B83D", "vtol_on": "#38BDF8", "utility": "#C084FC",
                                      "access": "#E5E7EB"},
                      "show": {"gear": True, "weapons": True, "turrets": True, "utility": True, "vtol": True, "access": False},
                      "view": {"mode": "top", "yaw": 35, "pitch": 30}, "margin": 0.08},
    "wireframes": {"delta_fighter": {"id": "delta_fighter", "name": "Delta fighter (built-in fallback)", "aspect": 0.95,
                                     "parts": [{"outline": [[1, 0.04], [0.1, 0.38], [-0.6, 0.95], [-0.9, 0.38], [-1, 0.2]],
                                                "z_top": 0.12, "z_bottom": -0.072, "mirror": True}],
                                     "gear": [[0.6, 0], [-0.4, 0.3]]}},
}
_WF_CACHE = {}           # path -> (stamp, data, problem)
WF_RECHECK_S = 3.0


def load_wireframes(path=WIREFRAMES_FILE):
    """The wireframes (cached; the file is checked for changes every few seconds, not parsed every frame).
    A missing or broken file gives FALLBACK_WIREFRAMES; wireframe_problem() then says why."""
    now = time.monotonic()
    hit = _WF_CACHE.get(path)
    if hit is not None and now - hit[3] < WF_RECHECK_S:
        return hit[1]
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if hit is not None and hit[0] == stamp:
        _WF_CACHE[path] = (hit[0], hit[1], hit[2], now)
        return hit[1]
    try:
        data, problem = read_wireframes(path), ""
    except (OSError, ValueError, ShipDbError) as exc:
        data, problem = FALLBACK_WIREFRAMES, "wireframe file %s cannot be used (%s: %s); a built-in outline is drawn" % (
            path, type(exc).__name__, exc)
    _WF_CACHE[path] = (stamp, data, problem, now)
    return data


def wireframe_problem(path=WIREFRAMES_FILE):
    """'' when the wireframe file is fine, else why the fallback outline is used."""
    load_wireframes(path)
    return _WF_CACHE[path][2]


def load_db(path):
    """-> the ship database with mfd.wireframes / mfd.default_style filled in. Raises ShipDbError."""
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            db = json.load(fh)
    except FileNotFoundError:
        raise ShipDbError("ship database not found: %s" % path)
    except (OSError, ValueError) as exc:
        raise ShipDbError("ship database %s cannot be read: %s: %s" % (path, type(exc).__name__, exc))
    if not isinstance(db, dict) or not isinstance(db.get("ships"), list):
        raise ShipDbError("ship database %s has no 'ships' list" % path)
    mfd = db.get("mfd")
    if not isinstance(mfd, dict):
        mfd = db["mfd"] = {}
    base = load_wireframes()
    wfs = mfd.get("wireframes") if isinstance(mfd.get("wireframes"), dict) else {}
    mfd["wireframes"] = dict(base["wireframes"], **{k: v for k, v in wfs.items() if wireframe_ok(v)})
    mfd["default_style"] = merge(base["default_style"], mfd.get("default_style") if isinstance(mfd.get("default_style"), dict) else {})
    if not isinstance(mfd.get("wireframe_styles"), dict):
        mfd["wireframe_styles"] = {}
    db["ships"] = [s for s in db["ships"] if isinstance(s, dict) and s.get("name")]
    add_variants(db["ships"])
    return db


def _variant_key(s):
    return str(s.get("class_name") or s.get("telemetry_key") or "")


def variant_labels(ships):
    """DB-3 in 0.4.10: {id(record): variant} for records that share a display name (Carrack / Carrack
    BIS2950). The variant is what the class name adds after the part the group has in common ("BIS2950",
    "FW 25", "Exec Military" -> "Military"); the plain base ship gets none. Same rule as the updater and
    the web configurator."""
    groups = {}
    for s in ships:
        if isinstance(s, dict) and isinstance(s.get("name"), str):
            groups.setdefault(s["name"].strip().lower(), []).append(s)
    out = {}
    for grp in groups.values():
        if len(grp) < 2:
            continue
        toks = [_variant_key(s).split("_") for s in grp]
        n = 0
        while all(len(t) > n for t in toks) and len({t[n].lower() for t in toks}) == 1:
            n += 1
        labels = [" ".join(t[n:]) for t in toks]
        if len(set(labels)) < len(labels):          # still ambiguous: the whole class name tells them apart
            labels = [_variant_key(s) or "#%d" % (i + 1) for i, s in enumerate(grp)]
        for s, lab in zip(grp, labels):
            if lab:
                out[id(s)] = lab
    return out


def add_variants(ships):
    """Fill "variant" (in memory) for records that share a name and have none of their own."""
    labels = variant_labels(ships)
    for s in ships:
        if isinstance(s, dict) and id(s) in labels and not (isinstance(s.get("variant"), str) and s["variant"].strip()):
            s["variant"] = labels[id(s)]
    return ships


def ship_label(ship):
    """The name shown for a ship: "Carrack (BIS2950)" when another record has the same name."""
    if not isinstance(ship, dict):
        return ""
    name = str(ship.get("name") or "")
    v = ship.get("variant")
    return "%s (%s)" % (name, v.strip()) if isinstance(v, str) and v.strip() else name


def empty_db():
    base = load_wireframes()
    # copies: the wireframe data is cached and shared (R2 in 0.4.8)
    return {"ships": [], "mfd": {"wireframes": copy.deepcopy(base["wireframes"]),
                                 "default_style": copy.deepcopy(base["default_style"]), "wireframe_styles": {}}}


def wireframe_stamp(path=WIREFRAMES_FILE):
    """Changes when the wireframe file changes (or becomes usable again)."""
    load_wireframes(path)
    hit = _WF_CACHE.get(path)
    return (hit[0], bool(hit[2])) if hit else None


ALARM_TYPES = {"name": str, "label": str, "color": str, "item": str, "note": str, "enabled": bool, "rise": bool,
               "flash_hz": "num", "hold_ms": "num", "min": "num"}


def _clean_alarm(al):
    """An alarm with every value of the wrong type left out (the drawing code then uses its default)."""
    out = {}
    for k, v in al.items():
        want = ALARM_TYPES.get(k)
        if want is None or (want == "num" and _num(v)) or (want is bool and isinstance(v, bool)) \
                or (want is str and isinstance(v, str)):
            out[k] = v
    return out


def effects_of(db):
    """Effect settings of a ship database, each value checked against the type of its default (bug fix N3 in
    0.4.8: a text such as decay_ms "fast" made every ship frame fail)."""
    eff = ((db or {}).get("mfd") or {}).get("effects")
    out = merge(DEFAULT_EFFECTS, {k: v for k, v in (eff or {}).items() if k != "alarms"} if isinstance(eff, dict) else {})
    out["shields"] = _clean(out.get("shields"), DEFAULT_EFFECTS["shields"])
    if isinstance(eff, dict) and isinstance(eff.get("alarms"), list):
        out["alarms"] = [_clean_alarm(a) for a in eff["alarms"] if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"]]
    return out


def guess_wireframe(name):
    text = re.sub(r"[_]+", " ", name or "")
    for pat, wf in GUESS_RULES:
        if re.search(pat, text):
            return wf
    return None


def find_ship(db, name):
    """Ship record for a telemetry ship name: exact key, wildcard pattern (longest wins), the name without a
    trailing instance number, then the longest class name the name starts with. None = not in the database."""
    if not name or not db:
        return None
    n = str(name).strip().lower()
    cands = [n]
    stripped = re.sub(r"_\d+$", "", n)
    if stripped != n:
        cands.append(stripped)
    for c in cands:
        for s in db["ships"]:
            for k in ("telemetry_key", "class_name", "name"):
                v = s.get(k)
                if isinstance(v, str) and v.strip().lower() == c:
                    return s
    best = None
    for s in db["ships"]:
        for p in s.get("match_patterns") or []:
            if isinstance(p, str) and fnmatch.fnmatch(n, p.lower()) and (best is None or len(p) > best[0]):
                best = (len(p), s)
    if best:
        return best[1]
    for s in db["ships"]:
        v = (s.get("class_name") or s.get("telemetry_key") or "")
        if v and n.startswith(v.lower()) and (best is None or len(v) > best[0]):
            best = (len(v), s)
    return best[1] if best else None


def effective_style(db, ship=None, wireframe_id=None):
    mfd = db["mfd"]
    wf = wireframe_id or (ship or {}).get("wireframe")
    ws = mfd.get("wireframe_styles", {}).get(wf) if isinstance(wf, str) else None
    own = (ship or {}).get("style")
    return clean_style(merge(merge(mfd["default_style"], ws if isinstance(ws, dict) else {}), own if isinstance(own, dict) else {}))


# ---------------------------------------------------------------- geometry (the same rules as the web configurator)

def _loops(part):
    pts = part["outline"]
    if min(p[1] for p in pts) < 0.02:
        return [pts + [[x, -y] for x, y in reversed(pts)]]
    return [pts, [[x, -y] for x, y in pts]]


def _half_width(wf, x):
    best = 0.0
    for p in wf["parts"]:
        for lp in _loops(p):
            for i, a in enumerate(lp):
                b = lp[(i + 1) % len(lp)]
                if a[0] != b[0] and (a[0] - x) * (b[0] - x) <= 0:
                    t = (x - a[0]) / (b[0] - a[0])
                    best = max(best, abs(a[1] + t * (b[1] - a[1])))
                elif a[0] == x:
                    best = max(best, abs(a[1]))
    return best


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def items_of(wf, ship):
    """-> [[kind, x, y]] mount icons (gun, missile, turret, pdc, utility, vtol, gear, access)."""
    out = []

    def add(kind, e):
        if not isinstance(e, dict) or not _num(e.get("x")) or not _num(e.get("y")):
            return
        x, y = max(-1.05, min(1.05, float(e["x"]))), max(-1.05, min(1.05, float(e["y"])))
        out.append([kind, x, y])
        if e.get("mirror") and abs(y) > 0.01:
            out.append([kind, x, -y])
    tmpl = [{"x": q[0], "y": q[1], "mirror": True} for q in _list(wf.get("gear")) if _point(q)]
    if ship:
        for e in _list(ship.get("weapons")):
            add("gun" if isinstance(e, dict) and e.get("type") == "gun" else "missile", e)
        for e in _list(ship.get("turrets")):
            add("pdc" if isinstance(e, dict) and e.get("kind") == "pdc" else "turret", e)
        for e in _list(ship.get("utility")):
            add("utility", e)
        for e in _list(ship.get("vtol")):
            add("vtol", e)
        acc = ship.get("access") or {}
        for lst in (acc.values() if isinstance(acc, dict) else []):
            for e in _list(lst):
                add("access", e)
        lg = ship.get("landing_gear") or {}
        legs = lg.get("legs") if isinstance(lg, dict) and lg.get("layout") != "template" and lg.get("legs") else None
        # DB-1 in 0.4.10: "none" = the port data shows neither gear legs nor a landing system (power suits,
        # wheeled vehicles): no gear icons, not the wireframe's template
        if not (isinstance(lg, dict) and lg.get("layout") == "none"):
            for e in _list(legs) or tmpl:
                add("gear", e)
    else:
        for e in tmpl:
            add("gear", e)
    if not (ship and ship.get("placement_locked")):
        xs = [q[0] for p in wf["parts"] for q in p["outline"]]
        for it in out:
            if it[0] == "gear":
                continue
            it[1] = max(min(xs) + 0.03, min(max(xs) - 0.03, it[1]))
            w = _half_width(wf, it[1]) * 0.85
            if abs(it[2]) > w:
                it[2] = math.copysign(w, it[2])
    return out


def rgba(hex_, opacity=1.0):
    h = (hex_ if isinstance(hex_, str) and hex_ else "#ffffff").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        r, g, b = 255, 255, 255
    opacity = float(opacity) if _num(opacity) else 1.0
    return (r, g, b, int(round(255 * max(0.0, min(1.0, opacity)))))


def render_ship(db, ship, size, states=None, wireframe_id=None, style=None, margin=None, ss=2):
    """The wireframe with mount icons as an RGB image (no effects)."""
    from PIL import Image, ImageDraw
    states = dict({"gear": "down", "weapon": "off", "vtol": "off"}, **(states or {}))
    mfd = db["mfd"]
    wf_id = wireframe_id or (ship or {}).get("wireframe")
    wf_id = wf_id if isinstance(wf_id, str) else None
    wf = mfd["wireframes"].get(wf_id) if wf_id else None
    if not wireframe_ok(wf):
        wf = mfd["wireframes"].get("delta_fighter")
    if not wireframe_ok(wf):
        wf = load_wireframes()["wireframes"]["delta_fighter"]
    st = clean_style(style) if style else effective_style(db, ship, wf_id)
    W, H = max(8, size[0]) * ss, max(8, size[1]) * ss
    m = min(W, H)
    mg = st.get("margin", 0.08) if margin is None else margin
    aspect = ship["width_m"] / ship["length_m"] if ship and _num(ship.get("length_m")) and _num(ship.get("width_m")) and ship["length_m"] > 0 else (wf["aspect"] if _num(wf.get("aspect")) and wf["aspect"] > 0 else 0.6)
    view = st.get("view") or {}
    top = view.get("mode", "top") != "25d"
    yaw = 0.0 if top else math.radians(float(view.get("yaw", 35)))
    pitch = math.pi / 2 if top else math.radians(float(view.get("pitch", 30)))

    def proj(v):
        x, y, z = v
        Y = y * aspect
        a = x * math.cos(yaw) - Y * math.sin(yaw)
        b = x * math.sin(yaw) + Y * math.cos(yaw)
        return (b, -(a * math.sin(pitch) + z * math.cos(pitch)))
    hull, detail = [], []
    for p in wf["parts"]:
        for lp in _loops(p):
            t = [(x, y, p.get("z_top", 0.05)) for x, y in lp]
            b = [(x, y, p.get("z_bottom", -0.05)) for x, y in lp]
            hull.append(t)
            if not top:
                detail.append(b + [b[0]])
                detail += [[t[i], b[i]] for i in range(len(lp))]
    for line in wf.get("details") or []:
        detail.append(line)
        if any(abs(p[1]) > 0.01 for p in line):
            detail.append([(x, -y, z) for x, y, z in line])
    ztop, zbot = wf["parts"][0].get("z_top", 0.05), wf["parts"][0].get("z_bottom", -0.05)
    show = st.get("show") or {}

    def want(k):
        if k == "gear":
            return show.get("gear") and states["gear"] != "up"
        if k in ("gun", "missile"):
            return show.get("weapons")
        if k in ("turret", "pdc"):
            return show.get("turrets")
        return show.get(k)
    icons = [(k, proj((x, y, zbot if k == "gear" else ztop))) for k, x, y in items_of(wf, ship) if want(k)]
    pts = [proj(v) for lp in hull for v in lp] + [p for _, p in icons]
    mx, Mx = min(p[0] for p in pts), max(p[0] for p in pts)
    my, My = min(p[1] for p in pts), max(p[1] for p in pts)
    S = float(st.get("icon_size", 0.08)) * m
    k = min((W * (1 - 2 * mg) - S) / ((Mx - mx) or 1), (H * (1 - 2 * mg) - S) / ((My - my) or 1))
    k = max(k, 0.01)
    cx, cy = (mx + Mx) / 2, (my + My) / 2

    def sc(p):
        return (W / 2 + (p[0] - cx) * k, H / 2 + (p[1] - cy) * k)

    def f(v):
        return sc(proj(v))
    img = Image.new("RGBA", (W, H), rgba(st.get("background", "#06131A"), st.get("background_opacity", 1.0)))

    def layer(fn):
        nonlocal img
        ly = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fn(ImageDraw.Draw(ly))
        img = Image.alpha_composite(img, ly)
    lw = max(1, round(float(st.get("line_width", 3)) * m / 720))
    dw = max(1, round(lw * float(st.get("detail_width_ratio", 0.55))))
    lc, lo = st.get("line_color", "#35E0C2"), float(st.get("line_opacity", 1.0))
    if float(st.get("fill_opacity", 0)) > 0:
        layer(lambda d: [d.polygon([f(v) for v in lp], fill=rgba(st.get("fill_color", lc), st["fill_opacity"])) for lp in hull])
    if float(st.get("detail_width_ratio", 0.55)) > 0:
        layer(lambda d: [d.line([f(v) for v in lp], fill=rgba(lc, float(st.get("detail_opacity", 0.8)) * lo), width=dw, joint="curve") for lp in detail])
    layer(lambda d: [d.line([f(v) for v in lp + [lp[0]]], fill=rgba(lc, lo), width=lw, joint="curve") for lp in hull])
    C = dict(DEFAULT_ICON_COLORS, **(st.get("icon_colors") or {}))
    wc = rgba(C.get(states["weapon"], C["off"]))
    gc = rgba(C["gear_moving"] if states["gear"] == "moving" else C["gear_down"])
    vc = rgba(C["vtol_on"] if states["vtol"] == "on" else C["off"])
    o = rgba(st.get("icon_outline", "#06131A"))
    r = S / 2
    ow = max(1, round(S * 0.06))

    def draw_icons(d):
        for kind, p in icons:
            x, y = sc(p)
            if kind == "gun":
                d.polygon([(x, y - r), (x + r * .8, y + r * .7), (x - r * .8, y + r * .7)], fill=wc, outline=o, width=ow)
            elif kind == "missile":
                d.rounded_rectangle([x - r * .32, y - r * .9, x + r * .32, y + r * .9], radius=r * .32, fill=wc, outline=o, width=ow)
            elif kind == "turret":
                for dx in (-r * .25, r * .25):
                    d.line([(x + dx, y), (x + dx, y - r * 1.3)], fill=wc, width=max(1, round(S * .14)))
                d.ellipse([x - r * .7, y - r * .7, x + r * .7, y + r * .7], fill=wc, outline=o, width=ow)
            elif kind == "pdc":
                d.ellipse([x - r * .4, y - r * .4, x + r * .4, y + r * .4], fill=wc, outline=o, width=ow)
            elif kind == "utility":
                d.polygon([(x, y - r * .8), (x + r * .8, y), (x, y + r * .8), (x - r * .8, y)], fill=rgba(C["utility"]), outline=o, width=ow)
            elif kind == "vtol":
                d.ellipse([x - r * .85, y - r * .85, x + r * .85, y + r * .85], outline=vc, width=max(1, round(S * .13)))
                d.line([(x - r * .5, y), (x + r * .5, y)], fill=vc, width=max(1, round(S * .11)))
                d.line([(x, y - r * .5), (x, y + r * .5)], fill=vc, width=max(1, round(S * .11)))
            elif kind == "gear":
                d.rounded_rectangle([x - r * .7, y - r * .7, x + r * .7, y + r * .7], radius=r * .3, fill=gc)
                d.line([(x - r * .38, y - r * .18), (x, y + r * .28), (x + r * .38, y - r * .18)], fill=o, width=max(1, round(S * .12)), joint="curve")
            elif kind == "access":
                d.rectangle([x - r * .45, y - r * .45, x + r * .45, y + r * .45], outline=rgba(C["access"]), width=max(1, round(S * .09)))
    layer(draw_icons)
    out = img.convert("RGB")
    return out.resize((W // ss, H // ss), Image.LANCZOS) if ss != 1 else out


DEFAULT_ICON_COLORS = {"off": "#5F6B73", "armed": "#F5B83D", "firing": "#F05252", "gear_down": "#4ADE80", "gear_moving": "#F5B83D",
                       "vtol_on": "#38BDF8", "utility": "#C084FC", "access": "#E5E7EB"}


def nearest_side(bearing, bearings):
    """The side (front / right / rear / left) whose reference bearing is closest (circular), or None."""
    if not _num(bearing):
        return None
    best = None
    for side, ref in (bearings or {}).items():
        if side in QUADRANTS and _num(ref):
            d = abs((bearing - ref + math.pi) % (2 * math.pi) - math.pi)
            if best is None or d < best[0]:
                best = (d, side)
    return best[1] if best else None


# ---------------------------------------------------------------- the live view

class ShipView:
    """Draws ship views for one controller. Keeps the database (reloaded when the file changes), a cache of
    wireframe pictures, and the effect state (shield hits by side, alarms)."""
    CACHE = 24

    def __init__(self, config, clock=time.monotonic, report=None):
        self.config = config
        self.clock = clock
        self.report = report or (lambda level, text: None)
        self.path = None
        self.mtime = None
        self.checked = -1e9
        self.db = None
        self.problem = ""
        self.cache = OrderedDict()
        self.found = {}
        self.side_hits = {}       # side -> (time, strength)
        self.last_hit = None
        self.alarm_until = {}     # name -> time
        self.last_vals = {}

    # ---- database
    def database(self):
        now = self.clock()
        if now - self.checked < 3.0 and self.db is not None:
            return self.db
        self.checked = now
        path = default_db_path(self.config)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = None
        wf_stamp = wireframe_stamp()
        # R3 in 0.4.8: a repaired wireframe file is used without waiting for a ship database change
        if self.db is not None and path == self.path and mtime == self.mtime and wf_stamp == getattr(self, "wf_stamp", None):
            return self.db
        self.path, self.mtime, self.wf_stamp = path, mtime, wf_stamp
        self.cache.clear()
        self.found.clear()
        if mtime is None:
            self.db, problem = empty_db(), "no ship database at %s (ships are shown with a guessed outline)" % path
        else:
            try:
                self.db, problem = load_db(path), ""
            except ShipDbError as exc:
                self.db, problem = empty_db(), str(exc)
        if problem and problem != self.problem:
            self.report("warning" if mtime is None else "error", problem)
        self.problem = problem
        wf_problem = wireframe_problem()
        if wf_problem and wf_problem != getattr(self, "wf_problem", ""):
            self.report("error", wf_problem)
        self.wf_problem = wf_problem
        return self.db

    def ship_for(self, name):
        db = self.database()
        if name not in self.found:
            ship = find_ship(db, name)
            guessed = None
            if ship is None and name:
                wf = guess_wireframe(name)
                if wf and wf in db["mfd"]["wireframes"]:
                    guessed = {"name": str(name), "wireframe": wf, "guessed": True}
            self.found[name] = ship or guessed
        return self.found[name]

    # ---- telemetry -> states
    @staticmethod
    def _state(store, key):
        if not key or key not in store.items:
            return None, cat.NODATA
        return store.read(key)

    def states(self, store, opts):
        _v, gear = self._state(store, opts["gear_item"])
        _v, vtol = self._state(store, opts["vtol_item"])
        firing = False
        for key in opts.get("firing_items") or []:
            item = store.items.get(key)
            if item is None:
                continue
            age = store.age(key)
            if age is None or age > FIRING_S:
                continue
            val, _s = store.read(key)
            if item["kind"] in ("counter", "pulse") or (_num(val) and val != 0):
                firing = True
                break
        return {"gear": gear if gear in ("up", "moving", "down") else "up",
                "vtol": "on" if vtol in ("on", "moving") else "off",
                "weapon": "firing" if firing else ("armed" if opts.get("weapon_idle", "armed") == "armed" else "off")}

    def update_effects(self, store, eff):
        """Follow shield hits and alarm triggers. -> (shield strength by side, active alarm or None)."""
        now = self.clock()
        sh = eff["shields"]
        out = {}
        if sh.get("enabled") and sh.get("hit_item") in store.items:
            age = store.age(sh["hit_item"])
            if age is not None:
                at = now - age
                if self.last_hit is None or at > self.last_hit + 1e-6:
                    self.last_hit = at
                    bearing, _s = self._state(store, sh.get("bearing_item"))
                    side = nearest_side(bearing, sh.get("bearings"))
                    strength, _s = self._state(store, sh.get("strength_item"))
                    sage = store.age(sh.get("strength_item")) if sh.get("strength_item") in store.items else None
                    strength = float(strength) if _num(strength) and sage is not None and sage < 1.0 else 0.5
                    for s in ([side] if side else QUADRANTS):
                        self.side_hits[s] = (at, max(0.0, min(1.0, strength)))
            decay = max(0.05, float(sh.get("decay_ms", 900)) / 1000.0)
            for side, (at, strength) in list(self.side_hits.items()):
                f = 1.0 - (now - at) / decay
                if f <= 0:
                    del self.side_hits[side]
                else:
                    out[side] = f * (0.45 + 0.55 * strength)
        active = None
        for al in eff.get("alarms") or []:
            if not al.get("enabled", True) or not al.get("item") or al["item"] not in store.items:
                continue
            name, key = al["name"], al["item"]
            item = store.items[key]
            hold = max(0.1, float(al.get("hold_ms", 1000)) / 1000.0)
            val, state = store.read(key)
            fire = False
            if item["kind"] == "pulse" and "min" not in al and not al.get("rise"):
                fire = state == "on"
            if al.get("rise"):
                prev = self.last_vals.get(name)
                if _num(val) and _num(prev) and val > prev + 1e-12:
                    fire = True
                self.last_vals[name] = val if _num(val) else prev
            if _num(al.get("min")) and _num(val) and val >= al["min"]:
                fire = True
            if fire:
                self.alarm_until[name] = now + hold
            if active is None and self.alarm_until.get(name, 0) > now:
                active = al
        return out, active

    # ---- drawing
    def image(self, width, height, store, view, title="", link=True):
        from PIL import Image, ImageDraw
        from . import render
        opts = dict(VIEW_DEFAULTS, **{k: v for k, v in (view or {}).items() if k in VIEW_DEFAULTS})
        db = self.database()
        eff = effects_of(db)
        name, _s = self._state(store, opts["ship_item"])
        ship = self.ship_for(name) if name else None
        states = self.states(store, opts)
        sh = eff["shields"]
        show_fx = bool(opts.get("effects")) and sh.get("enabled")
        margin = None
        if ship:
            style = effective_style(db, ship)
            if opts.get("mode") in ("top", "25d"):
                style = merge(style, {"view": {"mode": opts["mode"]}})
            margin = max(style.get("margin", 0.08), 0.5 - float(sh["radius"]) + float(sh["width"]) * 1.5 + 0.04) if show_fx else None
            # DB-3 in 0.4.10: records that share a name and a wireframe (Galaxy / Galaxy TEMP Cargo) got one picture
            key = (repr(ship.get("name")), repr(ship.get("class_name") or ship.get("telemetry_key")), id(ship), repr(ship.get("wireframe")), json.dumps(style, sort_keys=True, default=repr), tuple(sorted(states.items())), width, height, margin)
            base = self.cache.get(key)
            if base is None:
                try:
                    base = render_ship(db, ship, (width, height), states, style=style, margin=margin)
                except Exception as exc:  # noqa: BLE001  a damaged database entry must not stop the MFD
                    self.report("warning", "ship picture for %r cannot be drawn (%s: %s); check its entry in the ship database"
                                % (ship.get("name"), type(exc).__name__, exc))
                    base = Image.new("RGB", (max(1, width), max(1, height)), rgba(style.get("background"))[:3])
                    render.draw_text(ImageDraw.Draw(base), (width // 8, height // 3, width - width // 8, 2 * height // 3),
                                     "SHIP PICTURE ERROR", render.DIM)
                self.cache[key] = base
                while len(self.cache) > self.CACHE:
                    self.cache.popitem(last=False)
            else:
                self.cache.move_to_end(key)
            img = base.copy()
            bg = style.get("background", "#06131A")
        else:
            bg = (db["mfd"]["default_style"] or {}).get("background", "#06131A")
            img = Image.new("RGB", (max(1, width), max(1, height)), rgba(bg)[:3])
        draw = ImageDraw.Draw(img, "RGBA")
        w, h = img.size
        m = min(w, h)
        if not ship:
            render.draw_text(draw, (w // 8, h // 3, w - w // 8, 2 * h // 3),
                             (str(name) if name else ("NO DATA" if not link else "NO SHIP")), render.DIM)
            if name:
                render.draw_text(draw, (w // 6, 2 * h // 3, w - w // 6, 2 * h // 3 + max(10, h // 10)), "not in ship database", render.DIM)
        if show_fx:
            sides, alarm = self.update_effects(store, eff)
            rx, ry = w * float(sh["radius"]), h * float(sh["radius"])
            box = [w / 2 - rx, h / 2 - ry, w / 2 + rx, h / 2 + ry]
            for side, a0 in (("front", -90), ("right", 0), ("rear", 90), ("left", 180)):
                v = sides.get(side, 0.0)
                col = rgba(sh["hit_color"], v) if v > 0 else rgba(sh["color"], float(sh.get("idle_opacity", 0.35)))
                draw.arc(box, a0 - 40, a0 + 40, fill=col, width=max(1, round(m * float(sh["width"]) * (1.8 if v > 0 else 1.0))))
        else:
            alarm = self.update_effects(store, eff)[1] if opts.get("effects") else None
        if opts.get("show_name") and ship and h >= 120:
            label = ship_label(ship) + (" (outline guessed)" if ship.get("guessed") else "")
            render.draw_text(draw, (6, 2, w - 6, max(12, h // 16)), label.upper(), render.DIM, align="left")
        if not link and h >= 120:
            render.draw_text(draw, (w // 2, h - max(14, h // 14), w - 6, h - 2), "NO DATA", (255, 170, 0), align="right")
        if alarm:
            hz = max(0.5, float(alarm.get("flash_hz", 3)))
            if int(self.clock() * hz * 2) % 2 == 0:
                col = rgba(alarm.get("color", "#FF5A4F"))
                b = max(2, round(m * 0.035))
                draw.rectangle([b // 2, b // 2, w - 1 - b // 2, h - 1 - b // 2], outline=col, width=b)
                bh = max(12, round(m * 0.11))
                draw.rounded_rectangle([w * 0.18, h - bh - b * 1.5, w * 0.82, h - b * 1.5], radius=max(2, bh // 5), fill=col)
                render.draw_text(draw, (int(w * 0.2), int(h - bh - b * 1.5), int(w * 0.8), int(h - b * 1.5)),
                                 alarm.get("label", alarm["name"].upper()), rgba(bg)[:3])
        return img


def check_view(vname, view, items):
    """Problems of a ship view's settings (item keys)."""
    problems = []
    for k in ("ship_item", "gear_item", "vtol_item"):
        if view.get(k) and view[k] not in items:
            problems.append("view %s: %s %r is not a telemetry item" % (vname, k, view[k]))
    fi = view.get("firing_items")
    if fi is not None and not (isinstance(fi, list) and all(isinstance(x, str) for x in fi)):
        problems.append("view %s: firing_items must be a list of item keys" % vname)
    if view.get("weapon_idle", "armed") not in ("armed", "off"):
        problems.append("view %s: weapon_idle must be armed or off" % vname)
    if view.get("mode", "") not in ("", "top", "25d"):
        problems.append("view %s: mode must be top, 25d or empty" % vname)
    return problems
