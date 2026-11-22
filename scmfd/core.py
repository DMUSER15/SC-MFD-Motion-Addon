"""The MFD controller: telemetry + pages + button presses. No UI toolkit in here."""
import threading
import time

from . import actions, config as cfg, crashlog, render, ships
from . import catalog as cat


class SurfaceState:
    """What one surface (a window or a deck) is showing."""

    def __init__(self, name, layout_name, layout, interactive=True):
        self.name = name
        self.layout_name = layout_name
        self.layout = layout
        self.interactive = interactive
        self.page = 0
        self.view = None        # view override chosen by a button; None = the page's view
        self.pressed = {}       # cell -> time of the press (for the pressed look)
        self.held = {}          # cell -> key names held down by a "mirror" button
        self.since = {}         # (cell, state) -> time the cell entered that state (pictures "once")
        self.tray = None        # open tray of the page ("left" / "right"): its buttons cover the display
        self.tray_since = 0.0   # time of the last press while a tray is open (auto close)

    def page_obj(self):
        return self.layout["pages"][min(self.page, len(self.layout["pages"]) - 1)]

    def set_page(self, name):
        """Switch to a page by name; 'next' / 'prev' step through the pages. Closes an open tray."""
        pages = self.layout["pages"]
        if name in ("next", "prev"):
            self.page, self.view, self.tray = (self.page + (1 if name == "next" else -1)) % len(pages), None, None
            return True
        for i, page in enumerate(pages):
            if page["name"] == name:
                if i != self.page:
                    self.page, self.view = i, None
                self.tray = None
                return True
        return False

    def tray_buttons(self):
        """Buttons of the open tray: {cell: button} (empty when no tray is open)."""
        if not self.tray:
            return {}
        return ((self.page_obj().get("trays") or {}).get(self.tray) or {})

    def set_tray(self, name, now=0.0):
        """'left' / 'right' opens (or, when open, closes) that tray; 'close' closes any."""
        if name == "close" or self.tray == name:
            self.tray = None
        elif name in ((self.page_obj().get("trays") or {})):
            self.tray, self.tray_since = name, now
        return True


class Controller:
    def __init__(self, config, catalog, backend=None, clock=time.monotonic, start_threads=True, key_problem=""):
        from . import telemetry
        self.config = config
        self.catalog = catalog
        self.clock = clock
        self.store = telemetry.Store(catalog, clock=clock)
        self.key_problem = key_problem
        self.own_backend = backend is None      # a backend handed in (kept across restarts) is not closed here
        if backend is None:
            backend, self.key_problem = actions.make_backend((config.get("keys") or {}).get("backend", "auto"))
        self.backend = backend
        self.executor = actions.Executor(backend, tap_ms=cfg.as_int((config.get("keys") or {}).get("tap_ms", 60), 60, 10, 2000))
        if start_threads:
            self.executor.start()
        self.surfaces = []
        self.lock = threading.Lock()
        self._auto_state = None
        self.quit = False
        self.force = {}  # cell -> state name, used by the configurator preview
        # page / tray / view / reset / quit steps of a macro come from the key thread; they are applied in
        # tick() on the drawing thread (bug fix L3: they changed a surface while it was being drawn)
        import queue as _queue
        self.internal_steps = _queue.Queue()
        self.ships = ships.ShipView(config, clock=clock, report=lambda level, text: crashlog.report(level, text=text))
        self.draw_errors = 0            # pictures that could not be drawn (an ERROR tile was shown instead)
        self._draw_seen = set()
        if config.get("font"):
            render.set_font(config["font"])

    # ---- surfaces
    def add_surface(self, name, layout_name, interactive=True):
        st = SurfaceState(name, layout_name, self.config["layouts"][layout_name], interactive)
        self.surfaces.append(st)
        return st

    # ---- periodic work
    def apply_internal_steps(self):
        """Run the page / tray / view steps that macros queued (drawing thread)."""
        import queue as _queue
        while True:
            try:
                fn, step = self.internal_steps.get_nowait()
            except _queue.Empty:
                return
            fn(step)

    def tick(self):
        """Call a few times per second: macro page steps, automatic page switching, trays closing after a while."""
        self.apply_internal_steps()
        limit = cfg.as_int(self.config.get("tray_timeout_s", 10) or 0, 10, 0, 3600)
        if limit > 0:
            now = self.clock()
            for st in self.surfaces:
                if st.tray and now - st.tray_since > limit:
                    st.tray = None
        auto = self.config.get("auto_page") or {}
        if auto.get("enabled") and auto.get("field"):
            _val, state = self.store.read(auto["field"])
            if state != self._auto_state:
                self._auto_state = state
                target = (auto.get("map") or {}).get(state)
                if target:
                    for st in self.surfaces:
                        st.set_page(target)

    def link_ok(self):
        age = self.store.link_age()
        return age is not None and age < 3.0

    def flash_on(self, period_ms):
        period = max(100, cfg.as_int(period_ms or 400, 400))       # flash_ms as text (N3 in 0.4.8)
        return int(self.clock() * 1000 / period) % 2 == 0

    # ---- drawing
    def button_at(self, st, cell):
        """The button at a cell: the open tray's button there first, else the page's."""
        if st.tray:
            btn = st.tray_buttons().get(cell)
            if btn is not None:
                return btn
        return st.page_obj()["buttons"].get(cell)

    def overlay_cells(self, st):
        """Display cells covered by the open tray's buttons."""
        return [c for c in st.tray_buttons() if cfg.is_display(st.layout, *cfg.parse_cell(c))]

    def entered(self, st, cell, state):
        """Time the cell entered this state (for pictures played once)."""
        prev = st.since.get(cell)
        if prev is None or prev[0] != state:
            prev = st.since[cell] = (state, self.clock())
        return prev[1]

    # ---- drawing that never raises (bug fix N1 in 0.4.8): a drawing error shows an ERROR tile and is reported
    # once, instead of a Stream Deck being treated as unplugged or a window repainting with an exception
    def draw_failed(self, exc, where):
        self.draw_errors += 1
        sig = (where.split(" ", 1)[0], type(exc).__name__, str(exc)[:120])
        if sig not in self._draw_seen and len(self._draw_seen) < 50:
            self._draw_seen.add(sig)
            crashlog.report("error", exc, where="drawing " + where)

    def button_image(self, st, cell, size):
        try:
            return self._button_image(st, cell, size)
        except Exception as exc:  # noqa: BLE001
            self.draw_failed(exc, "button %s on %s" % (cell, st.name))
            return render.render_error(size, size)

    def display_image(self, st, width, height):
        try:
            return self._display_image(st, width, height)
        except Exception as exc:  # noqa: BLE001
            self.draw_failed(exc, "display on %s" % st.name)
            return render.render_error(width, height)

    def _button_image(self, st, cell, size):
        button = self.button_at(st, cell)
        if button is None:
            return render.render_empty(size)
        item = self.store.items.get(button.get("field")) if button.get("field") else None
        if item is None:
            value, state = None, "static"
        else:
            value, state = self.store.read(item["key"])
        if cell in self.force and self.force[cell] in cat.state_names(item):  # configurator preview
            state = self.force[cell]
        tray = actions.tray_target(button.get("action", ""))
        if tray and (st.tray == tray or (tray == "close" and st.tray)):    # the MORE key of the open tray closes it
            button = dict(button, label=button.get("label_open") or "CLOSE", glyph=button.get("glyph_open") or "none",
                          fg=button.get("fg_open") or "#ffffff", bg=button.get("bg_open") or "#2a3a4a")
            button.pop("states", None)
        style = render.resolve_style(item, button, state)
        now = self.clock()
        flash = bool(style.get("flash")) and self.flash_on(style.get("flash_ms"))
        pressed = (cell in st.pressed and now - st.pressed[cell] < 0.18) or cell in st.held
        return render.render_button(size, button, item, value, state, flash_on=flash, pressed=pressed,
                                    now=now, since=self.entered(st, cell, state))

    def view_image(self, view, width, height, title=""):
        """One display view as a picture: a ship view, or the widget grid."""
        if (view or {}).get("type") == "ship":
            return self.ships.image(max(1, width), max(1, height), self.store, view, title=title, link=self.link_ok())
        return render.render_display(width, height, view, self.store, title=title, link=self.link_ok(), now=self.clock())

    def _display_image(self, st, width, height):
        page = st.page_obj()
        vname = st.view or page.get("view") or ""
        img = self.view_image((self.config.get("views") or {}).get(vname), width, height, title=page["name"])
        return dim(img) if st.tray else img

    # ---- input
    def press(self, st, cell):
        """A button was pressed on a surface. Returns True if it did something."""
        if not st.interactive:
            return False
        button = self.button_at(st, cell)
        if button is None:
            return False
        st.pressed[cell] = self.clock()
        if st.tray:
            st.tray_since = self.clock()        # any touch keeps an open tray open
        try:
            steps = actions.parse_action(button.get("action", ""))
        except actions.ActionError:
            return False
        if not steps:
            return False
        if steps[0][0] == "mirror":
            if cell not in st.held:
                st.held[cell] = steps[0][1]
                self.executor.submit([("down", steps[0][1])], None)
            return True


        def internal(step):
            if step[0] == "page":
                st.set_page(step[1])
            elif step[0] == "tray":
                st.set_tray(step[1], self.clock())
            elif step[0] == "view":
                st.view = step[1]
            elif step[0] == "reset":
                self.store.reset_counters()
            elif step[0] == "quit":
                self.quit = True

        if all(s[0] in actions.INTERNAL for s in steps):
            for s in steps:
                internal(s)
        else:
            self.executor.submit(steps, lambda step: self.internal_steps.put((internal, step)))
        return True

    def release(self, st, cell):
        """The finger left a button: lets go of a "mirror" key. Returns True if it did something."""
        names = st.held.pop(cell, None)
        if names is None:
            return False
        self.executor.submit([("up", names)], None)
        return True

    def release_everything(self):
        for st in self.surfaces:
            for cell in list(st.held):
                self.release(st, cell)

    def close(self):
        self.release_everything()
        self.executor.stop()
        if self.executor.is_alive():
            self.executor.join(2.0)
        else:
            self.executor.release_all()
        if self.own_backend:
            try:
                self.backend.close()
            except Exception:
                pass


# ---------------------------------------------------------------- frame helpers (windows, previews)

def grid_geometry(layout, width, height, fit="square"):
    """-> (cell w, cell h, x origin, y origin, aux rect or None).
    fit 'square': square cells, centred. 'stretch': the grid fills the area (any screen shape).
    A layout with an extra screen ('aux') and no display cells gets a band under the grid for the display."""
    aux = None
    if layout.get("aux") and not cfg.has_display(layout):
        aw, ah = layout["aux"]
        band = max(24, min(int(height * 0.4), int(width * ah / max(1, aw))))
        aux = (0, height - band, width, band)
        height -= band
    if fit == "stretch":
        cw, ch = max(8, width // layout["cols"]), max(8, height // layout["rows"])
    else:
        cw = ch = max(8, int(min(width / layout["cols"], height / layout["rows"])))
    return cw, ch, (width - cw * layout["cols"]) // 2, (height - ch * layout["rows"]) // 2, aux


def grid_cell(layout, width, height, x, y, fit="square"):
    """Pixel -> cell key of the grid (display cells too), or None (outside the grid / in the aux band)."""
    cw, ch, ox, oy, aux = grid_geometry(layout, width, height, fit)
    if aux and y >= aux[1]:
        return None
    col, row = int((x - ox) // cw), int((y - oy) // ch)
    if not (0 <= row < layout["rows"] and 0 <= col < layout["cols"]):
        return None
    return cfg.cell_key(row, col)


def cell_at(layout, width, height, x, y, fit="square", overlay=()):
    """Pixel -> cell key, 'display', or None (outside the grid). Display cells listed in overlay (an open
    tray's buttons) are returned as cells."""
    cw, ch, ox, oy, aux = grid_geometry(layout, width, height, fit)
    if aux and y >= aux[1]:
        return "display"
    key = grid_cell(layout, width, height, x, y, fit)
    if key is None:
        return None
    if cfg.is_display(layout, *cfg.parse_cell(key)) and key not in overlay:
        return "display"
    return key


def dim(img, factor=0.4):
    """The display behind an open tray: darker, so the tray's buttons stand out."""
    from PIL import ImageEnhance
    return ImageEnhance.Brightness(img).enhance(factor)


def blend(under, button, alpha=0.88):
    """A tray button drawn over the (dimmed) display: mostly the button, a little of the ship shows through."""
    from PIL import Image
    if under.size != button.size:
        under = under.resize(button.size)
    return Image.blend(under.convert("RGB"), button.convert("RGB"), alpha)


def display_rect(layout, cw, ch=None, ox=0, oy=0):
    """Pixel rectangle (x, y, w, h) of the display cells, or None when the layout has none."""
    if not cfg.has_display(layout):
        return None
    ch = cw if ch is None else ch
    r0, c0, r1, c1 = layout["display"]
    return ox + c0 * cw, oy + r0 * ch, (c1 - c0 + 1) * cw, (r1 - r0 + 1) * ch


def unrotate(x, y, width, height, rotation):
    """Touch position on a window drawn rotated (width x height on screen) -> position in the upright picture."""
    rotation = int(rotation or 0) % 360
    if rotation == 90:
        return y, width - 1 - x
    if rotation == 180:
        return width - 1 - x, height - 1 - y
    if rotation == 270:
        return height - 1 - y, x
    return x, y


def frame_image(controller, st, width, height, fit="square", rotation=0):
    """The whole MFD (buttons + central display) as one image of width x height on screen."""
    from PIL import Image
    rotation = int(rotation or 0) % 360
    if rotation in (90, 270):
        width, height = height, width
    layout = st.layout
    cw, ch, ox, oy, aux = grid_geometry(layout, width, height, fit)
    size = min(cw, ch)
    frame = Image.new("RGB", (max(1, width), max(1, height)), (0, 0, 0))
    for row in range(layout["rows"]):
        for col in range(layout["cols"]):
            if cfg.is_display(layout, row, col):
                continue
            frame.paste(controller.button_image(st, cfg.cell_key(row, col), size),
                        (ox + col * cw + (cw - size) // 2, oy + row * ch + (ch - size) // 2))
    rect = display_rect(layout, cw, ch, ox, oy) or aux
    if rect:
        frame.paste(controller.display_image(st, rect[2], rect[3]), (rect[0], rect[1]))
        for cell in controller.overlay_cells(st):
            row, col = cfg.parse_cell(cell)
            x, y = ox + col * cw + (cw - size) // 2, oy + row * ch + (ch - size) // 2
            under = frame.crop((x, y, x + size, y + size))
            frame.paste(blend(under, controller.button_image(st, cell, size)), (x, y))
    if rotation:
        frame = frame.rotate(-rotation, expand=True)
    return frame
