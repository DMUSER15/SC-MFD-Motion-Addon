"""Stream Deck surface for any model the python-elgato-streamdeck library knows.

What a deck offers is asked from the device, not from a model list:
  keys          any rows x columns; perimeter keys are buttons, the layout's display rectangle is
                one graphic spread across its keys (decks too small for one have buttons only)
  touch strip   (Stream Deck +)  shows the central display; a tap goes to the next page
  info screen   (Stream Deck Neo) shows the central display
  dials         (Stream Deck +)  turning steps through the pages
  touch keys    (Stream Deck Neo) previous / next page
  no pictures   (Pedal)          keys only run their actions
USB, local. Only one program can own a deck: close other deck software first."""
import queue

from . import config as cfg, core


def list_decks():
    """-> list of deck objects. Empty when the library or a deck is missing."""
    try:
        from StreamDeck.DeviceManager import DeviceManager
        return list(DeviceManager().enumerate())
    except Exception:
        return []


def library_ok():
    try:
        from StreamDeck.DeviceManager import DeviceManager  # noqa: F401
        return True
    except Exception:
        return False


def deck_key(deck):
    """Identity of a deck that stays the same between enumerations (its USB path)."""
    try:
        return deck.id()
    except Exception:
        return id(deck)


def find_decks(skip=()):
    """-> list of {"key", "text", "serial", "problem"} for every deck plugged in (opens each one
    briefly to read its serial and size). problem = why it could not be opened (another program
    owns it, no access). Decks whose key is in skip are not opened."""
    out = []
    for deck in list_decks():
        key = deck_key(deck)
        if key in skip:
            continue
        rec = {"key": key, "text": "Stream Deck", "serial": "", "problem": ""}
        try:
            rec["text"] = deck.deck_type()
        except Exception:
            pass
        try:
            deck.open()
            try:
                rec["serial"] = deck.get_serial_number()
                rec["text"] = describe(capabilities(deck))
            finally:
                deck.close()
        except Exception as exc:
            rec["problem"] = str(exc) or type(exc).__name__
        out.append(rec)
    return out


def _helper(*names):
    from StreamDeck.ImageHelpers import PILHelper
    for name in names:
        fn = getattr(PILHelper, name, None)
        if fn:
            return fn
    return None


def native_image(deck, image, kind="key"):
    """PIL image -> the bytes this deck wants for a key / touch strip / info screen."""
    if kind == "touchscreen":
        conv = _helper("to_native_touchscreen_format")
    elif kind == "screen":
        conv = _helper("to_native_screen_format")
    else:
        conv = _helper("to_native_key_format", "to_native_format")
    return conv(deck, image)


def _size(deck, method):
    """(w, h) from a deck format method, or None if the deck has no such part."""
    try:
        size = getattr(deck, method)()["size"]
        w, h = int(size[0]), int(size[1])
        return (w, h) if w > 0 and h > 0 else None
    except Exception:
        return None


def capabilities(deck):
    """What this deck has (works on any library version that has the method, else assumes no)."""
    def call(name, default):
        try:
            return getattr(deck, name)()
        except Exception:
            return default
    rows, cols = deck.key_layout()
    visual = bool(call("is_visual", True))
    key = _size(deck, "key_image_format") if visual else None
    strip = _size(deck, "touchscreen_image_format") if call("is_touch", False) else None
    screen = None if strip else _size(deck, "screen_image_format")
    return {"rows": int(rows), "cols": int(cols), "visual": visual and key is not None, "key": key,
            "strip": strip, "screen": screen, "dials": int(call("dial_count", 0) or 0),
            "touch_keys": int(call("touch_key_count", 0) or 0), "type": str(call("deck_type", "Stream Deck"))}


def describe(caps):
    parts = ["%d x %d keys" % (caps["rows"], caps["cols"])]
    parts.append("%d x %d px" % caps["key"] if caps["visual"] else "no pictures")
    if caps["strip"]:
        parts.append("touch strip %d x %d" % caps["strip"])
    if caps["screen"]:
        parts.append("info screen %d x %d" % caps["screen"])
    if caps["dials"]:
        parts.append("%d dials" % caps["dials"])
    if caps["touch_keys"]:
        parts.append("%d touch keys" % caps["touch_keys"])
    return "%s: %s" % (caps["type"], ", ".join(parts))


class DeckSurface:
    def __init__(self, controller, deck, surf, convert=native_image):
        self.controller = controller
        self.deck = deck
        self.convert = convert
        self.events = queue.Queue()
        self.sent = {}
        self.dead = False
        self.note = ""
        self.reported = False
        deck.open()
        try:
            self._setup(deck, surf)
        except BaseException:
            # bug fix N2 in 0.4.8: a deck whose setup failed after open() stayed open ("in use" until restart)
            if getattr(self, "state", None) in controller.surfaces:
                controller.surfaces.remove(self.state)
            try:
                deck.close()
            except Exception:  # noqa: BLE001
                pass
            raise

    def _setup(self, deck, surf):
        controller = self.controller
        deck.reset()
        try:
            deck.set_brightness(int(surf.get("brightness", 60)))
        except Exception:
            pass
        self.caps = caps = capabilities(deck)
        self.rows, self.cols = caps["rows"], caps["cols"]
        self.extra = caps["strip"] or caps["screen"]          # (w, h) of the extra screen, if any
        self.extra_kind = "touchscreen" if caps["strip"] else ("screen" if caps["screen"] else None)
        where = surf.get("display_on", "auto")                 # auto | keys | screen
        on_keys = not self.extra if where == "auto" else where == "keys"
        if not caps["visual"]:
            on_keys = False
        config = controller.config
        name = surf.get("layout")
        lay = config["layouts"].get(name) if name not in ("auto", "", None) else None
        if lay is None or lay["rows"] != self.rows or lay["cols"] != self.cols:
            wanted = name if lay is not None else None
            name = cfg.layout_for_grid(config, self.rows, self.cols, on_keys if cfg.default_display(self.rows, self.cols) else None)
            if name is None:
                name = "%s %dx%d" % (caps["type"], self.rows, self.cols)
                self.generated = name
                items = [it["key"] for it in controller.catalog["items"]]
                config["layouts"][name] = cfg.make_layout(self.rows, self.cols, None if on_keys else [], self.extra,
                                                          items=items, views=config.get("views"))
                self.note = ("made a default layout %r for this deck (%s) for this run only; to keep and arrange one, "
                             "use Layout > New... with the %d x %d grid in the configurator" % (name, describe(caps), self.rows, self.cols))
            elif wanted:
                self.note = "layout %r does not fit this deck (%s): using %r" % (wanted, describe(caps), name)
        self.state = controller.add_surface(surf.get("name", "deck"), name, interactive=surf.get("mode", "touch") != "display")
        deck.set_key_callback(self._on_key)
        for setter, handler in (("set_dial_callback", self._on_dial), ("set_touchscreen_callback", self._on_touch)):
            try:
                getattr(deck, setter)(handler)
            except Exception:
                pass

    # ---- device threads: only queue
    def _on_key(self, _deck, key, down):
        self.events.put(("key" if down else "release", key))

    def _on_dial(self, _deck, _dial, event, value):
        if getattr(event, "name", str(event)).upper().endswith("TURN") and value:
            self.events.put(("page", "next" if value > 0 else "prev"))

    def _on_touch(self, _deck, event, _value):
        if getattr(event, "name", str(event)).upper().endswith("SHORT"):
            self.events.put(("page", "next"))

    def _handle_events(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "release":
                if value < self.rows * self.cols:
                    self.controller.release(self.state, cfg.cell_key(value // self.cols, value % self.cols))
            elif kind == "key" and value < self.rows * self.cols:
                self.controller.press(self.state, cfg.cell_key(value // self.cols, value % self.cols))
            elif kind == "key":   # touch keys beside the grid: first = previous page, others = next
                if self.state.interactive:
                    self.state.set_page("prev" if value == self.rows * self.cols else "next")
            elif self.state.interactive:
                self.state.set_page(value)

    def _fit(self, img, size):
        return img if img.size == tuple(size) else img.resize(tuple(size))

    def refresh(self):
        if self.dead:
            return
        self._handle_events()
        layout = self.state.layout
        try:
            if self.caps["visual"]:
                kw, kh = self.caps["key"]
                px = min(kw, kh)
                rect = core.display_rect(layout, px)
                display = self.controller.display_image(self.state, rect[2], rect[3]) if rect else None
                overlay = set(self.controller.overlay_cells(self.state))
                for row in range(self.rows):
                    for col in range(self.cols):
                        key = row * self.cols + col
                        if cfg.is_display(layout, row, col):
                            x, y = (col - layout["display"][1]) * px, (row - layout["display"][0]) * px
                            img = display.crop((x, y, x + px, y + px))
                            if cfg.cell_key(row, col) in overlay:      # a tray button over the dimmed display
                                img = core.blend(img, self.controller.button_image(self.state, cfg.cell_key(row, col), px))
                            sig = img.tobytes()
                        else:
                            img = self.controller.button_image(self.state, cfg.cell_key(row, col), px)
                            sig = img.tobytes()
                        if self.sent.get(key) != sig:
                            self.deck.set_key_image(key, self.convert(self.deck, self._fit(img, (kw, kh)), "key"))
                            self.sent[key] = sig
            if self.extra and not cfg.has_display(layout):
                w, h = self.extra
                img = self.controller.display_image(self.state, w, h)
                sig = img.tobytes()
                if self.sent.get("extra") != sig:
                    data = self.convert(self.deck, img, self.extra_kind)
                    if self.extra_kind == "touchscreen":
                        self.deck.set_touchscreen_image(data, 0, 0, w, h)
                    else:
                        self.deck.set_screen_image(data)
                    self.sent["extra"] = sig
        except Exception as exc:  # unplugged
            self.dead = True
            self.note = "Stream Deck lost: %s" % exc

    def close(self):
        for cell in list(self.state.held):
            self.controller.release(self.state, cell)
        try:
            self.deck.reset()
            self.deck.close()
        except Exception:
            pass
