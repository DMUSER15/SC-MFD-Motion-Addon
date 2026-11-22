"""MFD configuration file (mfd.json): surfaces, layouts, pages, buttons, views."""
import copy
import json
import os
import shutil

from . import DEFAULT_PORT, actions, bridge, paths
from . import catalog as cat


class ConfigError(ValueError):
    pass


def cell_key(row, col):
    return "%d,%d" % (row, col)


def parse_cell(key):
    r, c = key.split(",")
    return int(r), int(c)


def has_display(layout):
    return bool(layout.get("display"))


def is_display(layout, row, col):
    if not layout.get("display"):
        return False
    r0, c0, r1, c1 = layout["display"]
    return r0 <= row <= r1 and c0 <= col <= c1


def default_display(rows, cols):
    """Display rectangle for a grid: the interior; none on grids too small to have one."""
    if rows >= 3 and cols >= 3:
        return [1, 1, rows - 2, cols - 2]
    return []


# Ready-made grids for the configurator's "New layout": name -> (rows, cols, display on the keys, extra screen w x h)
PRESETS = {
    "Touch screen / monitor 7x7": (7, 7, True, None),
    "Touch screen wide 5x9": (5, 9, True, None),
    "Touch screen small 4x6": (4, 6, True, None),
    "Stream Deck 3x5 (Original, MK.2)": (3, 5, True, None),
    "Stream Deck XL 4x8": (4, 8, True, None),
    "Stream Deck Mini 2x3": (2, 3, False, None),
    "Stream Deck + 2x4 with touch strip": (2, 4, False, [800, 100]),
    "Stream Deck Neo 2x4 with info screen": (2, 4, False, [248, 58]),
    "Stream Deck Pedal 1x3 (no pictures)": (1, 3, False, None),
}
PAGE_ITEMS = (("FLIGHT", ("gear", "engines", "vtol", "boost", "decoupled", "speed", "g_load", "atmosphere", "role", "ship")),
              ("COMBAT", ("shield_hit", "under_fire", "hull_damage", "hits", "shots", "missiles", "countermeasures", "boost", "gear", "role")),
              ("FOOT", ("heart", "stance", "foot_speed", "role")))


def button_cells(layout):
    """Button cells in filling order: top row, then the sides (left/right by row), then the bottom row."""
    rows, cols = layout["rows"], layout["cols"]
    cells = [(r, c) for r in range(rows) for c in range(cols) if not is_display(layout, r, c)]
    if not has_display(layout):
        return cells
    r0, c0, r1, c1 = layout["display"]
    top = [x for x in cells if x[0] < r0]
    bottom = [x for x in cells if x[0] > r1]
    left = [x for x in cells if r0 <= x[0] <= r1 and x[1] < c0]
    right = [x for x in cells if r0 <= x[0] <= r1 and x[1] > c1]
    mixed = []
    for i in range(max(len(left), len(right))):
        mixed += left[i:i + 1] + right[i:i + 1]
    return top + mixed + bottom


def make_layout(rows, cols, display=None, aux=None, items=None, views=None, fill=True):
    """A layout for any grid. display: None = automatic, [] = none, or [r0, c0, r1, c1].
    aux = [w, h] of an extra screen that shows the central display (deck touch strip / info screen).
    fill=True puts the default pages and buttons on it (only items that exist in the catalog)."""
    layout = {"rows": rows, "cols": cols, "display": default_display(rows, cols) if display is None else list(display),
              "pages": [{"name": "MAIN", "view": "", "buttons": {}}]}
    if aux:
        layout["aux"] = [int(aux[0]), int(aux[1])]
    if not fill:
        return layout
    cells = button_cells(layout)
    small = not has_display(layout) or (layout["display"][2] - layout["display"][0] + 1) < 3
    if len(cells) >= 7:
        nav_cells = cells[-3:]
        bottom = sorted(x for x in cells if x[0] == rows - 1)
        if has_display(layout) and len(bottom) >= 3:
            # three neighbouring cells on the bottom row, as near the middle as possible
            runs = [bottom[i:i + 3] for i in range(len(bottom) - 2) if bottom[i + 2][1] - bottom[i][1] == 2]
            nav_cells = min(runs, key=lambda run: abs(run[1][1] - (cols - 1) / 2.0)) if runs else bottom[-3:]
    else:
        nav_cells = cells[-1:] if len(cells) >= 2 else []
    free = [x for x in cells if x not in nav_cells]
    pages = []
    for name, keys in PAGE_ITEMS:
        buttons = {}
        usable = [k for k in keys if items is None or k in items]
        for (r, c), key in zip(free, usable):
            buttons[cell_key(r, c)] = {"field": key, "action": ""}
        if len(nav_cells) == 3:
            for (r, c), target in zip(nav_cells, [n for n, _k in PAGE_ITEMS]):
                on = target == name
                buttons[cell_key(r, c)] = {"label": target, "action": "page " + target, "glyph": "page",
                                           "fg": "#ffffff" if on else "#80a0b0", "bg": "#1c2c3c" if on else "#0c1218"}
        elif nav_cells:
            r, c = nav_cells[0]
            buttons[cell_key(r, c)] = {"label": name, "action": "page next", "glyph": "page"}
        view = ("DECK " + name) if small else name
        pages.append({"name": name, "view": view if (views is None or view in views) else "", "buttons": buttons})
    layout["pages"] = pages
    return layout


def layout_for_grid(config, rows, cols, on_keys=None):
    """Name of a layout with this grid. on_keys True/False = must (not) have its display on the keys."""
    for name, lay in config["layouts"].items():
        if lay["rows"] == rows and lay["cols"] == cols and (on_keys is None or has_display(lay) == on_keys):
            return name
    return None


def swap_cells(layout, page_index, a, b):
    """Move/swap two button cells of a page. Display cells cannot hold buttons."""
    for cell in (a, b):
        r, c = parse_cell(cell)
        if is_display(layout, r, c):
            return False
    buttons = layout["pages"][page_index]["buttons"]
    ba, bb = buttons.pop(a, None), buttons.pop(b, None)
    if ba is not None:
        buttons[b] = ba
    if bb is not None:
        buttons[a] = bb
    return True


WIDGET_TYPES = ("readout", "bar", "lamp", "text", "picture")
VIEW_TYPES = ("widgets", "ship")     # ship: the current ship's wireframe (scmfd/ships.py) fills the display
SURFACE_TYPES = ("window", "deck")


def as_int(value, default, lo=None, hi=None):
    """value as an int within lo..hi, else default (settings read while drawing must never raise: B7)."""
    try:
        if isinstance(value, bool):
            raise TypeError
        out = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    if lo is not None and out < lo:
        return lo
    if hi is not None and out > hi:
        return hi
    return out


def _int_problem(where, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not lo <= value <= hi:
        return "%s must be a number %d-%d (got %r)" % (where, lo, hi, value)
    return ""


def _obj(value, what):
    if not isinstance(value, dict):
        raise ConfigError("%s must be an object" % what)
    return value


def _check_style(where, style, problems):
    """Picture settings of one button / state / widget."""
    if not isinstance(style, dict):
        problems.append("%s: style must be an object" % where)
        return
    mode = style.get("image_mode")
    if mode not in (None, "", "loop", "once", "value"):
        problems.append("%s: image_mode must be loop, once or value" % where)
    if "frame_ms" in style and not (isinstance(style["frame_ms"], (int, float)) and 20 <= style["frame_ms"] <= 10000):
        problems.append("%s: frame_ms must be 20-10000" % where)
    imgs = style.get("images")
    if imgs is not None and not (isinstance(imgs, list) and all(isinstance(i, str) for i in imgs)):
        problems.append("%s: images must be a list of file names" % where)
    if style.get("image_fit") not in (None, "", "symbol", "full"):
        problems.append("%s: image_fit must be symbol or full" % where)


def validate(config, catalog):
    """Returns a list of problems (empty = fine). Raises ConfigError on structural errors."""
    problems = []
    if not isinstance(config, dict) or not isinstance(config.get("layouts"), dict) or not config["layouts"]:
        raise ConfigError("config needs a 'layouts' object with at least one layout")
    items = cat.by_key(catalog)
    views = config.setdefault("views", {})
    if not isinstance(views, dict):
        raise ConfigError("'views' must be an object")
    if not isinstance(config.setdefault("surfaces", []), list):
        raise ConfigError("'surfaces' must be a list")
    config.setdefault("port", DEFAULT_PORT)
    err = bridge.port_problem(config["port"], {"taps": (catalog.get("db") or {}).get("taps")})
    if err:
        problems.append("telemetry port: " + err)
    for vname, view in views.items():
        _obj(view, "view %s" % vname)
        if view.get("type", "widgets") not in VIEW_TYPES:
            problems.append("view %s: type must be one of %s" % (vname, ", ".join(VIEW_TYPES)))
        if view.get("type") == "ship":
            from .ships import check_view
            problems += check_view(vname, view, items)
            continue
        if not isinstance(view.setdefault("widgets", []), list):
            raise ConfigError("view %s: 'widgets' must be a list" % vname)
        if "cols" in view:
            err = _int_problem("view %s: cols" % vname, view["cols"], 1, 12)
            if err:
                problems.append(err)
        for i, wd in enumerate(view["widgets"]):
            _obj(wd, "view %s widget %d" % (vname, i + 1))
            if "span" in wd:
                err = _int_problem("view %s widget %d: span" % (vname, i + 1), wd["span"], 1, 12)
                if err:
                    problems.append(err)
            if wd.get("field") not in items:
                problems.append("view %s: unknown telemetry item %r" % (vname, wd.get("field")))
            if wd.get("type", "readout") not in WIDGET_TYPES:
                problems.append("view %s: widget type must be one of %s" % (vname, ", ".join(WIDGET_TYPES)))
            _check_style("view %s widget %d" % (vname, i + 1), wd, problems)
    for lname, lay in config["layouts"].items():
        _obj(lay, "layout %s" % lname)
        try:
            rows, cols = int(lay["rows"]), int(lay["cols"])
            lay["display"] = list(lay.get("display") or [])
            r0, c0, r1, c1 = [int(v) for v in lay["display"]] or (0, 0, 0, 0)
        except (KeyError, TypeError, ValueError):
            raise ConfigError("layout %s needs rows, cols and display [r0, c0, r1, c1] (or [] for none)" % lname)
        if rows < 1 or cols < 1 or rows > 32 or cols > 32 or not (0 <= r0 <= r1 < rows and 0 <= c0 <= c1 < cols):
            raise ConfigError("layout %s: grid or display rectangle out of range" % lname)
        if any(isinstance(v, bool) or float(v) != int(float(v)) for v in [lay["rows"], lay["cols"]] + lay["display"]):
            problems.append("layout %s: rows, cols and display must be whole numbers (rounded down)" % lname)
        # stored as ints: 7.0 or "7" passed the check above but broke every frame (N3 in 0.4.8)
        lay["rows"], lay["cols"] = rows, cols
        lay["display"] = [r0, c0, r1, c1] if lay["display"] else []
        pages = lay.get("pages")
        if not isinstance(pages, list) or not pages:
            raise ConfigError("layout %s has no pages" % lname)
        for i, page in enumerate(pages):
            _obj(page, "layout %s page %d" % (lname, i + 1))
            if not isinstance(page.get("name"), str) or not page["name"]:
                raise ConfigError("layout %s page %d needs a name" % (lname, i + 1))
            if not isinstance(page.setdefault("buttons", {}), dict):
                raise ConfigError("layout %s page %s: 'buttons' must be an object" % (lname, page["name"]))
        names = [p["name"] for p in pages]
        for page in pages:
            if page.get("view") and page["view"] not in views:
                problems.append("layout %s page %s: unknown view %r" % (lname, page["name"], page["view"]))
            trays = page.get("trays") or {}
            if not isinstance(trays, dict) or set(trays) - {"left", "right"} or not all(isinstance(t, dict) for t in trays.values()):
                raise ConfigError("layout %s page %s: 'trays' must be {\"left\": {cell: button}, \"right\": {...}}" % (lname, page["name"]))
            cells = [(cell, btn, None) for cell, btn in page["buttons"].items()]
            cells += [(cell, btn, tname) for tname, tray in trays.items() for cell, btn in tray.items()]
            for cell, btn, tname in cells:
                try:
                    r, c = parse_cell(cell)
                except ValueError:
                    raise ConfigError("layout %s: bad cell %r" % (lname, cell))
                where = "layout %s page %s%s cell %s" % (lname, page["name"], (" %s tray" % tname) if tname else "", cell)
                _obj(btn, where)
                if not (0 <= r < rows and 0 <= c < cols) or (is_display(lay, r, c) and not tname):
                    problems.append("%s: not a button cell" % where)
                if btn.get("field") and btn["field"] not in items:
                    problems.append("%s: unknown telemetry item %r" % (where, btn["field"]))
                _check_style(where, btn, problems)
                for sname, style in (btn.get("states") or {}).items():
                    _check_style("%s state %s" % (where, sname), style, problems)
                err = actions.check_action(btn.get("action", ""))
                if err:
                    problems.append("%s: action: %s" % (where, err))
                    continue
                for step in actions.parse_action(btn.get("action", "")):
                    if step[0] == "page" and step[1] not in names and step[1] not in ("next", "prev"):
                        problems.append("%s: action: no page %r" % (where, step[1]))
                    if step[0] == "view" and step[1] not in views:
                        problems.append("%s: action: no view %r" % (where, step[1]))
                    if step[0] == "tray" and step[1] != "close" and step[1] not in trays:
                        problems.append("%s: action: page %s has no %s tray" % (where, page["name"], step[1]))
    for key in ("ships_db", "font"):          # N3 in 0.4.8: a number here broke every ship frame / every text
        if config.get(key) not in (None, "") and not isinstance(config.get(key), str):
            problems.append("setting %s must be a file name (got %r); not used" % (key, config.get(key)))
    for key, lo, hi in (("fps", 2, 30), ("tray_timeout_s", 0, 3600)):
        if key in config:
            err = _int_problem("setting %s" % key, config[key], lo, hi)
            if err:
                problems.append(err)
    keys = config.get("keys") or {}
    if isinstance(keys, dict) and "tap_ms" in keys:
        err = _int_problem("keys tap_ms", keys["tap_ms"], 10, 2000)
        if err:
            problems.append(err)
    for i, surf in enumerate(config["surfaces"]):
        _obj(surf, "surface %d" % (i + 1))
        sname = "surface %r" % surf.get("name")
        for key, lo, hi in (("width", 50, 16384), ("height", 50, 16384), ("brightness", 0, 100)):
            if key in surf:
                err = _int_problem("%s: %s" % (sname, key), surf[key], lo, hi)
                if err:
                    problems.append(err)
        if "rotation" in surf and surf["rotation"] not in (0, 90, 180, 270, "0", "90", "180", "270", None):
            problems.append("%s: rotation must be 0, 90, 180 or 270 (got %r)" % (sname, surf["rotation"]))
        if surf.get("fit") not in (None, "", "square", "stretch"):
            problems.append("%s: fit must be square or stretch" % sname)
        if surf.get("type") not in SURFACE_TYPES:
            problems.append("surface %r: type must be window or deck" % surf.get("name"))
        if surf.get("layout") not in config["layouts"] and not (surf.get("type") == "deck" and surf.get("layout") in ("auto", "", None)):
            problems.append("surface %r: unknown layout %r" % (surf.get("name"), surf.get("layout")))
    return problems


def load(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def save(path, config):
    from . import fsutil
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    fsutil.write_text(path, json.dumps(config, indent=1, ensure_ascii=False) + "\n")


def user_files():
    """-> (layout file, items file) actually used: yours, else mfd-2's (legacy), else the defaults."""
    lay = paths.layout_file()
    items = paths.items_file()
    legacy = paths.legacy_dir()
    if not os.path.exists(lay):
        lay = os.path.join(legacy, "mfd.json") if os.path.exists(os.path.join(legacy, "mfd.json")) else paths.default_layout_file()
    if not os.path.exists(items):
        items = os.path.join(legacy, "mfd_fields.json") if os.path.exists(os.path.join(legacy, "mfd_fields.json")) else paths.default_items_file()
    return lay, items


def load_all(layout_path=None, items_path=None, where=None):
    """-> (config, catalog, problems). Reads the field database (bridge or fallback) every time,
    so fields the bridge adds appear without an MFD change."""
    from . import fielddb
    lay_default, items_default = user_files()
    db, info, problems = fielddb.load(where)
    item_problems = []
    user, resets = cat.load_items(items_path or items_default, item_problems)
    catalog, more = cat.build(db, user, info, extra_resets=resets)
    more = item_problems + more
    config = load(layout_path or lay_default)
    problems = problems + more + validate(config, catalog)
    return config, catalog, problems


NEW_SETTINGS = {"ships_db": "", "tray_timeout_s": 10}    # settings added after 0.3.0, with their defaults


def add_new_defaults(user, defaults):
    """Add the default layouts and views your mfd.json does not have yet (by name), and new settings.
    Never changes or removes anything of yours. -> list of what was added."""
    added = []
    for section in ("views", "layouts"):
        mine = user.setdefault(section, {})
        for name, value in (defaults.get(section) or {}).items():
            if name not in mine:
                mine[name] = copy.deepcopy(value)
                added.append("%s %s" % (section[:-1], name))
    for key, value in NEW_SETTINGS.items():
        if key not in user:
            user[key] = defaults.get(key, value)
            added.append("setting " + key)
    return added


def clone(obj):
    return copy.deepcopy(obj)
