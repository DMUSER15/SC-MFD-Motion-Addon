"""The MFD configurator (PySide6): arrange buttons, pick telemetry items, set
per-state graphics and flash colours, edit display views, surfaces and the item catalog."""
import json
import os

from PySide6 import QtCore, QtGui, QtWidgets

from . import actions, catalog as cat, config as cfg, core, crashlog, paths, render, sim, surface_deck
from .surface_qt import pil_to_qimage, screen_list

Qt = QtCore.Qt
NONE_FIELD = "(plain button, no telemetry)"
ITEM_TEMPLATE = {"key": "new_item", "label": "New item", "short": "NEW", "field": "ev3.id4", "kind": "state",
                 "states": [{"name": "off", "max": 0.5, "text": "OFF", "glyph": "ring", "fg": "#607080", "bg": "#0c1218"},
                            {"name": "on", "min": 0.5, "text": "ON", "glyph": "dot", "fg": "#7CFC00", "bg": "#10300c"}]}
ITEM_HELP = ("Your items: one JSON object each. key: unique name. field: a database field such as ev3.id92 (or ev / id "
             "for a field the database does not have yet). Database fields [db] appear automatically and show the raw value "
             "with its unit; use 'Copy to my items' to style one. kind: state | number | text | counter | pulse | raw. "
             "transform: mag | x | y | z | abs. "
             "scale / offset. states: name + min (inclusive) / max (exclusive) + text, glyph, fg, bg, flash, flash_color, "
             "flash_ms, image, image_mode, frame_ms. debounce_ms, hold_ms (pulse), when {eq|min|max} (counter, pulse), "
             "stale_s, max_len, fmt, unit, min, max. "
             "Glyphs: " + ", ".join(render.GLYPHS))


class ColorButton(QtWidgets.QPushButton):
    changed = QtCore.Signal(str)

    def __init__(self, value="#000000"):
        super().__init__()
        self.setFixedWidth(70)
        self.clicked.connect(self.pick)
        self.set(value)

    def set(self, value):
        self.value = value or "#000000"
        self.setText(self.value)
        lum = sum(render.color(self.value))
        self.setStyleSheet("background:%s; color:%s;" % (self.value, "#000" if lum > 380 else "#fff"))

    def pick(self):
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.value), self, "Colour")
        if col.isValid():
            self.set(col.name())
            self.changed.emit(self.value)


class GridView(QtWidgets.QWidget):
    """Live picture of one page; click selects a button, drag moves or swaps it."""
    selected = QtCore.Signal(str)
    moved = QtCore.Signal(str, str)

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumSize(420, 420)
        self.sel = None
        self.drag_from = None
        self.drag_pos = None

    def cell(self, pos):
        st = self.editor.state
        if not st:
            return None
        if st.tray:    # editing a tray: every cell can hold a tray button
            return core.grid_cell(st.layout, self.width(), self.height(), pos.x(), pos.y())
        return core.cell_at(st.layout, self.width(), self.height(), pos.x(), pos.y())

    def paintEvent(self, _ev):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("#000"))
        st = self.editor.state
        if st is None:
            return
        painter.drawImage(0, 0, pil_to_qimage(core.frame_image(self.editor.controller, st, self.width(), self.height())))
        cw, ch, ox, oy, _aux = core.grid_geometry(st.layout, self.width(), self.height())
        for key, colour in ((self.sel, "#00e0ff"), (self.cell(self.drag_pos) if self.drag_pos else None, "#ffb000")):
            if key and key != "display":
                r, c = cfg.parse_cell(key)
                painter.setPen(QtGui.QPen(QtGui.QColor(colour), 3))
                painter.drawRect(ox + c * cw + 1, oy + r * ch + 1, cw - 3, ch - 3)
        painter.end()

    def mousePressEvent(self, ev):
        key = self.cell(ev.position())
        if key and key != "display":
            self.sel = self.drag_from = key
            self.selected.emit(key)
            self.update()

    def mouseMoveEvent(self, ev):
        if self.drag_from:
            self.drag_pos = ev.position()
            self.update()

    def mouseReleaseEvent(self, ev):
        key = self.cell(ev.position())
        src, self.drag_from, self.drag_pos = self.drag_from, None, None
        if src and key and key not in ("display", src):
            self.sel = key
            self.moved.emit(src, key)
        self.update()


class Editor(QtWidgets.QMainWindow):
    def __init__(self, config, catalog, layout_path=None, fields_path=None):
        super().__init__()
        self.config, self.catalog = config, catalog
        self.layout_path = layout_path or paths.layout_file()
        self.fields_path = fields_path or paths.items_file()
        self.controller = core.Controller(config, catalog, backend=actions.LogBackend(), start_threads=False)
        self.state = None
        self.cell = None
        self.loading = False
        self.demo = None
        self.setWindowTitle("SC MFD configurator")
        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._layout_tab(), "Buttons")
        tabs.addTab(self._views_tab(), "Display views")
        tabs.addTab(self._items_tab(), "Telemetry items")
        tabs.addTab(self._surfaces_tab(), "Surfaces and settings")
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        save = QtWidgets.QPushButton("Save")
        save.clicked.connect(self.save)
        self._boxes = []
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self._btn("Error logs…", self.open_logs))
        bottom.addWidget(save)
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.addWidget(tabs)
        lay.addLayout(bottom)
        self.setCentralWidget(box)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(120)
        self.close_answer = None    # tests: "save" | "discard" | "cancel" instead of asking
        self.reload_all()
        self.saved = self.snapshot()

    def snapshot(self):
        return json.dumps([self.config, self.catalog["user"]], sort_keys=True, default=str)

    def dirty(self):
        return self.snapshot() != self.saved

    # ------------------------------------------------------------ helpers
    def field_names(self):
        """Choices for a button: your items by key, then the database fields as 'ev3.id92  Landing gear [db]'."""
        self.field_map = {NONE_FIELD: ""}
        out = [NONE_FIELD]
        for it in self.catalog["items"]:
            text = it["key"] if it.get("origin") != "db" else "%s  %s [db]" % (it["key"], it.get("label", ""))
            self.field_map[text] = it["key"]
            out.append(text)
        return out

    def field_text(self, key):
        for text, k in getattr(self, "field_map", {}).items():
            if k == key and text != NONE_FIELD:
                return text
        return NONE_FIELD

    def select_field(self, key):
        """Pick the button's telemetry item by key (what a click in the list does)."""
        self.field_box.setCurrentText(self.field_text(key))

    def _combo(self, slot=None, items=()):
        box = QtWidgets.QComboBox()
        box.addItems(list(items))
        if slot:
            box.currentIndexChanged.connect(lambda _i: (not self.loading) and slot())
        return box

    def _fill(self, box, items, current=None):
        box.blockSignals(True)
        box.clear()
        box.addItems(list(items))
        if current in items:
            box.setCurrentText(current)
        box.blockSignals(False)

    def _btn(self, text, slot):
        b = QtWidgets.QPushButton(text)
        b.clicked.connect(slot)
        return b

    def _ask(self, title, label, text=""):
        value, ok = QtWidgets.QInputDialog.getText(self, title, label, text=text)
        return value.strip() if ok and value.strip() else None

    def _tick(self):
        self.controller.tick() if self.demo else None
        self.grid.update()
        self._view_preview()

    def problems(self):
        try:
            return cfg.validate(self.config, self.catalog)
        except cfg.ConfigError as exc:
            return [str(exc)]

    def show_status(self, text=None):
        probs = self.problems()
        self.status.setText(text or ("%d problem(s): %s" % (len(probs), "; ".join(probs[:3])) if probs else "No problems."))
        self.status.setStyleSheet("color:%s;" % ("#c06000" if probs else "#208020"))

    def reload_all(self):
        self.loading = True
        self._fill(self.layout_box, list(self.config["layouts"]), self.layout_box.currentText())
        self._fill(self.view_list_box, list(self.config["views"]), self.view_list_box.currentText())
        self._fill(self.surf_box, [s.get("name", "?") for s in self.config["surfaces"]], self.surf_box.currentText())
        self._fill(self.field_box, self.field_names())
        self.items_list.clear()
        self.items_list.addItems(self.item_rows())
        self.loading = False
        self._layout_changed()
        self._view_selected()
        self._surface_selected()
        self._load_settings()
        self.show_status()

    # ------------------------------------------------------------ tab 1: buttons
    def _layout_tab(self):
        self.layout_box = self._combo(self._layout_changed)
        self.page_box = self._combo(self._page_changed)
        self.page_view_box = self._combo(self._page_view_changed)
        self.tray_box = self._combo(self._tray_changed, ("(page)", "left tray", "right tray"))
        self.tray_box.setToolTip("Edit the page's buttons, or a tray: buttons that cover the display while the tray is open.\n"
                                 "A button with the action 'tray left' / 'tray right' opens and closes it (it shows CLOSE while open).")
        self.demo_check = QtWidgets.QCheckBox("Preview with demo data")
        self.demo_check.toggled.connect(self._toggle_demo)
        top = QtWidgets.QHBoxLayout()
        for w in (QtWidgets.QLabel("Layout"), self.layout_box, self._btn("New…", self._new_layout), self._btn("Grid…", self._edit_grid),
                  self._btn("Delete", self._del_layout), QtWidgets.QLabel("Page"), self.page_box, self._btn("Add", self._add_page), self._btn("Rename", self._rename_page),
                  self._btn("Delete", self._del_page), QtWidgets.QLabel("Display view"), self.page_view_box,
                  QtWidgets.QLabel("Edit"), self.tray_box):
            top.addWidget(w)
        top.addStretch(1)
        top.addWidget(self.demo_check)
        self.grid = GridView(self)
        self.grid.selected.connect(self._cell_selected)
        self.grid.moved.connect(self._cell_moved)

        self.cell_label = QtWidgets.QLabel("Click a button position. Drag a button to move or swap it.")
        self.cell_label.setWordWrap(True)
        self.field_box = self._combo(self._field_changed)
        self.label_edit = QtWidgets.QLineEdit()
        self.label_edit.textEdited.connect(lambda t: self._set_btn("label", t))
        self.action_edit = QtWidgets.QLineEdit()
        self.action_edit.setPlaceholderText("e.g.  N   |  RALT+K  |  hold 800 F  |  page COMBAT  |  LALT+N; wait 200; view RAW")
        self.action_edit.setToolTip(actions.__doc__)
        self.action_edit.textEdited.connect(self._action_changed)
        self.action_note = QtWidgets.QLabel("")
        self.state_box = self._combo(self._state_changed)
        self.glyph_box = self._combo(lambda: self._set_style("glyph", self.glyph_box.currentText()), render.GLYPHS)
        self.text_edit = QtWidgets.QLineEdit()
        self.text_edit.textEdited.connect(lambda t: self._set_style("text", t))
        self.fg_btn, self.bg_btn, self.flash_btn = ColorButton(), ColorButton(), ColorButton()
        self.fg_btn.changed.connect(lambda v: self._set_style("fg", v))
        self.bg_btn.changed.connect(lambda v: self._set_style("bg", v))
        self.flash_btn.changed.connect(lambda v: self._set_style("flash_color", v))
        self.flash_check = QtWidgets.QCheckBox("Flash the background in this state")
        self.flash_check.toggled.connect(lambda v: (not self.loading) and self._set_style("flash", bool(v)))
        self.flash_ms = QtWidgets.QSpinBox()
        self.flash_ms.setRange(100, 3000)
        self.flash_ms.setSingleStep(50)
        self.flash_ms.setSuffix(" ms")
        self.flash_ms.valueChanged.connect(lambda v: (not self.loading) and self._set_style("flash_ms", int(v)))
        self.image_edit = QtWidgets.QLineEdit()
        self.image_edit.setPlaceholderText("picture, animated GIF, or a folder of pictures (a sequence)")
        self.image_edit.editingFinished.connect(self._image_typed)
        img_row = QtWidgets.QHBoxLayout()
        img_row.addWidget(self.image_edit)
        img_row.addWidget(self._btn("Files…", self._browse_image))
        img_row.addWidget(self._btn("Folder…", self._browse_folder))
        img_row.addWidget(self._btn("Clear", self._clear_image))
        self.img_mode = self._combo(lambda: self._set_style("image_mode", self.img_mode.currentText()), ("loop", "once", "value"))
        self.img_mode.setToolTip("loop: play the pictures over and over. once: play when the state begins, then hold the last.\n"
                                 "value: the telemetry value picks the picture (first = item min, last = item max), e.g. a gauge.")
        self.frame_ms = QtWidgets.QSpinBox()
        self.frame_ms.setRange(20, 10000)
        self.frame_ms.setSingleStep(10)
        self.frame_ms.setSuffix(" ms per picture")
        self.frame_ms.valueChanged.connect(lambda v: (not self.loading) and self._set_style("frame_ms", int(v)))
        self.img_fit = self._combo(lambda: self._set_style("image_fit", self.img_fit.currentText()), ("symbol", "full"))
        self.img_fit.setToolTip("symbol: picture in the middle, caption and value around it. full: picture fills the key.")
        self.show_text = QtWidgets.QCheckBox("Caption and value over a full picture")
        self.show_text.toggled.connect(lambda v: (not self.loading) and self._set_style("show_text", bool(v)))
        seq_row = QtWidgets.QHBoxLayout()
        for w in (self.img_mode, self.frame_ms, self.img_fit):
            seq_row.addWidget(w)
        form = QtWidgets.QFormLayout()
        form.addRow(self.cell_label)
        form.addRow("Telemetry item", self.field_box)
        form.addRow("Caption", self.label_edit)
        form.addRow("Key action", self.action_edit)
        form.addRow("", self.action_note)
        form.addRow(QtWidgets.QLabel("<b>Graphic per state</b>"))
        form.addRow("State", self.state_box)
        form.addRow("Symbol", self.glyph_box)
        form.addRow("Picture", img_row)
        form.addRow("Sequence", seq_row)
        form.addRow(self.show_text)
        form.addRow("Text", self.text_edit)
        form.addRow("Text colour", self.fg_btn)
        form.addRow("Background", self.bg_btn)
        form.addRow(self.flash_check)
        form.addRow("Flash colour", self.flash_btn)
        form.addRow("Flash period", self.flash_ms)
        form.addRow(self._btn("Reset this state to the item's defaults", self._reset_state))
        form.addRow(self._btn("Remove this button", self._remove_button))
        self.props = QtWidgets.QWidget()
        self.props.setLayout(form)
        self.props.setFixedWidth(380)
        body = QtWidgets.QHBoxLayout()
        body.addWidget(self.grid, 1)
        body.addWidget(self.props)
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)
        lay.addLayout(top)
        lay.addLayout(body, 1)
        return tab

    def layout_obj(self):
        return self.config["layouts"].get(self.layout_box.currentText())

    def _layout_changed(self):
        lay = self.layout_obj()
        self.controller.surfaces.clear()
        self.state = self.controller.add_surface("preview", self.layout_box.currentText()) if lay else None
        self.loading = True
        self._fill(self.page_box, [p["name"] for p in lay["pages"]] if lay else [])
        self.loading = False
        self._page_changed()

    def tray_name(self):
        return {"left tray": "left", "right tray": "right"}.get(self.tray_box.currentText())

    def _tray_changed(self):
        if self.state is None:
            return
        self.state.tray = self.tray_name()
        self.grid.sel = self.cell = None
        self._cell_selected(None)

    def _page_changed(self):
        if self.state is None:
            return
        self.state.page = max(0, self.page_box.currentIndex())
        self.state.view = None
        self.state.tray = self.tray_name()
        self.loading = True
        self._fill(self.page_view_box, ["(none)"] + list(self.config["views"]), self.state.page_obj().get("view") or "(none)")
        self.loading = False
        self.grid.sel = self.cell = None
        self._cell_selected(None)

    def _page_view_changed(self):
        name = self.page_view_box.currentText()
        self.state.page_obj()["view"] = "" if name == "(none)" else name
        self.show_status()

    def _grid_dialog(self, title, rows, cols, display, aux, presets=False):
        """Ask for a grid. -> (name or None, rows, cols, display, aux, fill) or None when cancelled."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(title)
        form = QtWidgets.QFormLayout(dlg)
        name = QtWidgets.QLineEdit()
        preset = QtWidgets.QComboBox()
        preset.addItems(["(custom)"] + list(cfg.PRESETS))
        spins = {}
        for key, lo, hi, val in (("rows", 1, 16, rows), ("cols", 1, 24, cols)):
            spins[key] = QtWidgets.QSpinBox()
            spins[key].setRange(lo, hi)
            spins[key].setValue(val)
        on_keys = QtWidgets.QCheckBox("Central display takes a block of cells")
        on_keys.setChecked(bool(display))
        rect = QtWidgets.QLineEdit(", ".join(str(v + 1) for v in display) if display else "")
        rect.setPlaceholderText("first row, first column, last row, last column  (empty = automatic)")
        extra = QtWidgets.QLineEdit("%d x %d" % tuple(aux) if aux else "")
        extra.setPlaceholderText("extra screen for the display, e.g. 800 x 100 (Stream Deck + strip); empty = none")
        fill = QtWidgets.QCheckBox("Fill with the default pages and buttons")
        fill.setChecked(True)

        def use_preset(_i):
            if preset.currentText() in cfg.PRESETS:
                r, c, keys, ax = cfg.PRESETS[preset.currentText()]
                spins["rows"].setValue(r)
                spins["cols"].setValue(c)
                on_keys.setChecked(keys)
                rect.setText("")
                extra.setText("%d x %d" % tuple(ax) if ax else "")
                if not name.text().strip():
                    name.setText(preset.currentText())
        preset.currentIndexChanged.connect(use_preset)
        if presets:
            form.addRow("Device", preset)
            form.addRow("Name", name)
        form.addRow("Rows", spins["rows"])
        form.addRow("Columns", spins["cols"])
        form.addRow(on_keys)
        form.addRow("Display cells", rect)
        form.addRow("Extra screen", extra)
        if presets:
            form.addRow(fill)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        form.addRow(box)
        if getattr(self, "auto_accept", None) is not None:   # tests: fill the dialog without showing it
            self.auto_accept(name, preset, spins, on_keys, rect, extra, fill)
        elif dlg.exec() != QtWidgets.QDialog.Accepted:
            return None
        r, c = spins["rows"].value(), spins["cols"].value()
        disp = []
        if on_keys.isChecked():
            nums = [int(v) - 1 for v in rect.text().replace(";", ",").split(",") if v.strip().isdigit()]
            disp = nums if len(nums) == 4 and 0 <= nums[0] <= nums[2] < r and 0 <= nums[1] <= nums[3] < c else cfg.default_display(r, c)
        nums = [int(v) for v in extra.text().lower().replace("x", " ").split() if v.isdigit()]
        ax = nums[:2] if len(nums) >= 2 and min(nums[:2]) > 0 else None
        return name.text().strip(), r, c, disp, ax, fill.isChecked()

    def _new_layout(self):
        got = self._grid_dialog("New layout", 5, 5, [1, 1, 3, 3], None, presets=True)
        if not got:
            return
        name, rows, cols, disp, aux, fill = got
        name = name or "Layout %dx%d" % (rows, cols)
        if name in self.config["layouts"]:
            self.show_status("A layout named %s already exists." % name)
            return
        self.config["layouts"][name] = cfg.make_layout(rows, cols, disp, aux, items=[it["key"] for it in self.catalog["items"]],
                                                       views=self.config["views"], fill=fill)
        self.reload_all()
        self.layout_box.setCurrentText(name)

    def _edit_grid(self):
        lay = self.layout_obj()
        if not lay:
            return
        got = self._grid_dialog("Grid of %s" % self.layout_box.currentText(), lay["rows"], lay["cols"], lay.get("display"), lay.get("aux"))
        if not got:
            return
        _name, rows, cols, disp, aux, _fill = got
        lay.update({"rows": rows, "cols": cols, "display": disp})
        lay.pop("aux", None)
        if aux:
            lay["aux"] = aux
        dropped = 0
        for page in lay["pages"]:   # buttons that no longer have a cell are removed
            for cell in list(page["buttons"]):
                r, c = cfg.parse_cell(cell)
                if r >= rows or c >= cols or cfg.is_display(lay, r, c):
                    del page["buttons"][cell]
                    dropped += 1
            for tray in (page.get("trays") or {}).values():
                for cell in list(tray):
                    r, c = cfg.parse_cell(cell)
                    if r >= rows or c >= cols:
                        del tray[cell]
                        dropped += 1
        self._layout_changed()
        self.show_status("Grid changed%s." % ((", %d button(s) outside the new grid removed" % dropped) if dropped else ""))

    def _del_layout(self):
        name = self.layout_box.currentText()
        if len(self.config["layouts"]) > 1 and QtWidgets.QMessageBox.question(self, "Delete layout", "Delete layout %s?" % name) == QtWidgets.QMessageBox.Yes:
            del self.config["layouts"][name]
            self.reload_all()

    def _add_page(self):
        name = self._ask("Add page", "Page name:")
        lay = self.layout_obj()
        if name and lay and name not in [p["name"] for p in lay["pages"]]:
            lay["pages"].append({"name": name, "view": "", "buttons": {}})
            self._layout_changed()
            self.page_box.setCurrentText(name)

    def _rename_page(self):
        page = self.state.page_obj() if self.state else None
        name = self._ask("Rename page", "New name:", page["name"]) if page else None
        if name:
            old, page["name"] = page["name"], name
            for p in self.layout_obj()["pages"]:  # keep "page NAME" actions pointing at it
                for b in list(p["buttons"].values()) + [b for t in (p.get("trays") or {}).values() for b in t.values()]:
                    if b.get("action"):
                        b["action"] = "; ".join("page " + name if s.strip() == "page " + old else s.strip() for s in b["action"].split(";"))
            self._layout_changed()
            self.page_box.setCurrentText(name)

    def _del_page(self):
        lay = self.layout_obj()
        if lay and len(lay["pages"]) > 1:
            del lay["pages"][self.state.page]
            self._layout_changed()
            self.show_status()

    def _toggle_demo(self, on):
        if on:
            self.controller.force.clear()
            self.demo = sim.DemoFeeder(self.controller.store)
            self.demo.start()
        elif self.demo:
            self.demo.running = False
            self.demo = None
            self.controller.store.set_catalog(self.catalog)
            self._state_changed()

    def buttons_obj(self, create=False):
        """The buttons being edited: the page's, or the selected tray's."""
        page = self.state.page_obj()
        tray = self.tray_name()
        if not tray:
            return page["buttons"]
        if create:
            return page.setdefault("trays", {}).setdefault(tray, {})
        return (page.get("trays") or {}).get(tray) or {}

    def button(self, create=False):
        if self.state is None or not self.cell:
            return None
        buttons = self.buttons_obj(create)
        if create and self.cell not in buttons:
            buttons[self.cell] = {"field": "", "action": ""}
        return buttons.get(self.cell)

    def _cell_selected(self, key):
        self.cell = key
        btn = self.button()
        self.loading = True
        self.props.setEnabled(bool(key))
        where = " (%s)" % self.tray_box.currentText() if self.tray_name() else ""
        self.cell_label.setText(("Position row %s, column %s%s" % (tuple(int(v) + 1 for v in key.split(",")) + (where,))) if key
                                else "Click a button position. Drag a button to move or swap it.")
        self.field_box.setCurrentText(self.field_text((btn or {}).get("field")))
        self.label_edit.setText((btn or {}).get("label", ""))
        self.action_edit.setText((btn or {}).get("action", ""))
        self.action_note.setText("")
        item = self.controller.store.items.get((btn or {}).get("field"))
        self._fill(self.state_box, cat.state_names(item) if btn else [])
        self.loading = False
        self._state_changed()

    def _cell_moved(self, src, dst):
        if self.tray_name():
            tray = self.buttons_obj(create=True)
            a, b = tray.pop(src, None), tray.pop(dst, None)
            if a is not None:
                tray[dst] = a
            if b is not None:
                tray[src] = b
        else:
            cfg.swap_cells(self.state.layout, self.state.page, src, dst)
        self.controller.force.clear()
        self._cell_selected(dst)

    def _field_changed(self):
        name = self.field_map.get(self.field_box.currentText(), "")
        btn = self.button(create=True)
        btn["field"] = name
        btn.pop("states", None)
        self._cell_selected(self.cell)
        self.show_status()

    def _set_btn(self, key, value):
        if self.loading:
            return
        self.button(create=True)[key] = value

    def _action_changed(self, text):
        self._set_btn("action", text)
        err = actions.check_action(text)
        self.action_note.setText(err or "")
        self.action_note.setStyleSheet("color:#c00000;")
        self.show_status()

    def _state_changed(self):
        btn, state = self.button(), self.state_box.currentText()
        self.controller.force.clear()
        if not btn or not state:
            return
        if not self.demo:
            self.controller.force[self.cell] = state
        item = self.controller.store.items.get(btn.get("field"))
        style = render.resolve_style(item, btn, state)
        self.loading = True
        self.glyph_box.setCurrentText(style["glyph"] if style["glyph"] in render.GLYPHS else "none")
        self.text_edit.setText(style.get("text", ""))
        self.text_edit.setEnabled(state != "value")
        self.fg_btn.set(style["fg"])
        self.bg_btn.set(style["bg"])
        self.flash_btn.set(style["flash_color"])
        self.flash_check.setChecked(bool(style.get("flash")))
        self.flash_ms.setValue(int(style.get("flash_ms", 400)))
        imgs = style.get("images")
        self.image_edit.setText(("%d pictures: %s ..." % (len(imgs), imgs[0])) if imgs else (style.get("image") or ""))
        self.img_mode.setCurrentText(style.get("image_mode") or "loop")
        self.frame_ms.setValue(int(style.get("frame_ms") or 100))
        self.img_fit.setCurrentText(style.get("image_fit") or "symbol")
        self.show_text.setChecked(bool(style.get("show_text")) if style.get("show_text") is not None else style.get("image_fit") != "full")
        self.loading = False

    def _set_style(self, key, value):
        btn, state = self.button(create=True), self.state_box.currentText()
        if self.loading or not state:
            return
        btn.setdefault("states", {}).setdefault(state, {})[key] = value
        self.grid.update()

    def _reset_state(self):
        btn = self.button()
        if btn:
            (btn.get("states") or {}).pop(self.state_box.currentText(), None)
            self._state_changed()

    def _remove_button(self):
        if self.state and self.cell:
            self.buttons_obj().pop(self.cell, None)
            self._cell_selected(self.cell)
            self.show_status()

    def set_pictures(self, files):
        """One file (a picture or an animated GIF), a folder, or several files (played in this order)."""
        btn, state = self.button(create=True), self.state_box.currentText()
        if not btn or not state:
            return
        style = btn.setdefault("states", {}).setdefault(state, {})
        style.pop("image", None)
        style.pop("images", None)
        if isinstance(files, (list, tuple)) and len(files) > 1:
            style["images"] = list(files)
        elif files:
            style["image"] = files[0] if isinstance(files, (list, tuple)) else files
        self._state_changed()
        self.grid.update()

    def _image_typed(self):
        if not self.loading and not self.image_edit.text().strip().endswith("..."):
            self.set_pictures([self.image_edit.text().strip()] if self.image_edit.text().strip() else [])

    def _browse_image(self):
        files, _f = QtWidgets.QFileDialog.getOpenFileNames(self, "Pictures (several = a sequence, in name order)", "",
                                                          "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.apng)")
        if files:
            self.set_pictures(sorted(files))

    def _browse_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Folder of pictures (played in name order)")
        if path:
            self.set_pictures([path])

    def _clear_image(self):
        self.set_pictures([])

    # ------------------------------------------------------------ tab 2: views
    def _views_tab(self):
        self.view_list_box = self._combo(self._view_selected)
        self.view_cols = QtWidgets.QSpinBox()
        self.view_cols.setRange(1, 6)
        self.view_cols.valueChanged.connect(self._view_cols_changed)
        self.widget_table = QtWidgets.QTableWidget(0, 6)
        self.widget_table.setHorizontalHeaderLabels(["Type", "Telemetry item", "Caption (optional)", "Width (columns)",
                                                     "Picture (type picture: file / folder)", "Picture mode"])
        self.widget_table.horizontalHeader().setStretchLastSection(True)
        self.widget_table.setColumnWidth(1, 180)
        self.widget_table.setColumnWidth(2, 180)
        self.widget_table.cellChanged.connect(self._widget_cell_changed)
        self.view_pic = QtWidgets.QLabel()
        self.view_pic.setFixedSize(420, 420)
        self.view_type = self._combo(self._view_type_changed, ("widgets", "ship"))
        self.view_type.setToolTip("widgets: readouts, lamps, bars and pictures in a grid.\n"
                                  "ship: the current ship's wireframe with gear / VTOL / weapons, shield arcs and alarms.")
        top = QtWidgets.QHBoxLayout()
        for w in (QtWidgets.QLabel("View"), self.view_list_box, self._btn("New…", self._new_view), self._btn("Delete", self._del_view),
                  QtWidgets.QLabel("Type"), self.view_type, QtWidgets.QLabel("Columns"), self.view_cols):
            top.addWidget(w)
        top.addStretch(1)
        self.ship_box = QtWidgets.QWidget()
        sform = QtWidgets.QFormLayout(self.ship_box)
        self.sv = {}
        for key, label in (("ship_item", "Ship name item"), ("gear_item", "Landing gear item"), ("vtol_item", "VTOL item")):
            self.sv[key] = self._combo(self._ship_view_edit)
            sform.addRow(label, self.sv[key])
        self.sv["firing_items"] = QtWidgets.QLineEdit()
        self.sv["firing_items"].setToolTip("Items whose posts mean 'weapons firing' (comma separated), e.g. shots, ev13.id42")
        self.sv["firing_items"].editingFinished.connect(self._ship_view_edit)
        sform.addRow("Firing items", self.sv["firing_items"])
        self.sv["weapon_idle"] = self._combo(self._ship_view_edit, ("armed", "off"))
        self.sv["weapon_idle"].setToolTip("Colour of weapons that are not firing (the game sends no 'armed' state)")
        sform.addRow("Weapons when not firing", self.sv["weapon_idle"])
        self.sv["mode"] = self._combo(self._ship_view_edit, ("(each ship's saved view)", "top", "25d"))
        sform.addRow("2D / 2.5D", self.sv["mode"])
        self.sv["show_name"] = QtWidgets.QCheckBox("Show the ship's name")
        self.sv["effects"] = QtWidgets.QCheckBox("Shield arcs and alarms")
        for w in (self.sv["show_name"], self.sv["effects"]):
            w.toggled.connect(lambda _v: self._ship_view_edit())
            sform.addRow(w)
        note = QtWidgets.QLabel("Line colours, thickness, background and icon placement are saved per ship / per wireframe in the "
                                "ship database (web configurator: tools/sc_mfd_configurator.html). Shield and alarm settings are "
                                "in the same database (mfd.effects).")
        note.setWordWrap(True)
        sform.addRow(note)
        sform.addRow(self._btn("Open the web wireframe configurator", self.open_web_configurator))
        btns = QtWidgets.QHBoxLayout()
        for text, slot in (("Add item", self._add_widget), ("Remove", self._del_widget), ("Up", lambda: self._move_widget(-1)), ("Down", lambda: self._move_widget(1))):
            btns.addWidget(self._btn(text, slot))
        btns.addStretch(1)
        left = QtWidgets.QVBoxLayout()
        left.addLayout(top)
        left.addWidget(self.widget_table, 1)
        left.addWidget(self.ship_box, 1)
        self.widget_btns = QtWidgets.QWidget()
        self.widget_btns.setLayout(btns)
        left.addWidget(self.widget_btns)
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(tab)
        lay.addLayout(left, 1)
        lay.addWidget(self.view_pic)
        return tab

    def view_obj(self):
        return self.config["views"].get(self.view_list_box.currentText())

    def _view_selected(self):
        view = self.view_obj()
        self.loading = True
        self.widget_table.setRowCount(0)
        is_ship = bool(view) and view.get("type") == "ship"
        self.view_type.setCurrentText("ship" if is_ship else "widgets")
        self.widget_table.setVisible(not is_ship)
        self.widget_btns.setVisible(not is_ship)
        self.view_cols.setEnabled(not is_ship)
        self.ship_box.setVisible(is_ship)
        if is_ship:
            from .ships import VIEW_DEFAULTS
            opts = dict(VIEW_DEFAULTS, **view)
            keys = [it["key"] for it in self.catalog["items"]]
            for k in ("ship_item", "gear_item", "vtol_item"):
                self._fill(self.sv[k], keys, opts[k])
            self.sv["firing_items"].setText(", ".join(opts.get("firing_items") or []))
            self.sv["weapon_idle"].setCurrentText(opts.get("weapon_idle", "armed"))
            self.sv["mode"].setCurrentText(opts["mode"] if opts.get("mode") in ("top", "25d") else "(each ship's saved view)")
            self.sv["show_name"].setChecked(bool(opts.get("show_name")))
            self.sv["effects"].setChecked(bool(opts.get("effects")))
            self.loading = False
            return
        if view:
            self.view_cols.setValue(int(view.get("cols", 2)))
            for row, wd in enumerate(view.setdefault("widgets", [])):
                self.widget_table.insertRow(row)
                tbox = self._combo(lambda r=row: self._widget_combo(r), cfg.WIDGET_TYPES)
                tbox.setCurrentText(wd.get("type", "readout"))
                fbox = self._combo(lambda r=row: self._widget_combo(r), [it["key"] for it in self.catalog["items"]])
                fbox.setCurrentText(wd.get("field", ""))
                self.widget_table.setCellWidget(row, 0, tbox)
                self.widget_table.setCellWidget(row, 1, fbox)
                self.widget_table.setItem(row, 2, QtWidgets.QTableWidgetItem(wd.get("label", "")))
                self.widget_table.setItem(row, 3, QtWidgets.QTableWidgetItem(str(wd.get("span", 1))))
                self.widget_table.setItem(row, 4, QtWidgets.QTableWidgetItem(wd.get("image", "")))
                mbox = self._combo(lambda r=row: self._widget_combo(r), ("value", "loop", "once"))
                mbox.setCurrentText(wd.get("image_mode", "value"))
                self.widget_table.setCellWidget(row, 5, mbox)
        self.loading = False

    def _view_type_changed(self):
        view = self.view_obj()
        if view is None:
            return
        if self.view_type.currentText() == "ship":
            from .ships import VIEW_DEFAULTS
            view["type"] = "ship"
            for k, v in VIEW_DEFAULTS.items():
                view.setdefault(k, list(v) if isinstance(v, list) else v)
        else:
            view.pop("type", None)
            view.setdefault("widgets", [])
            view.setdefault("cols", 2)
        self._view_selected()
        self.show_status()

    def _ship_view_edit(self):
        view = self.view_obj()
        if self.loading or not view or view.get("type") != "ship":
            return
        for k in ("ship_item", "gear_item", "vtol_item"):
            view[k] = self.sv[k].currentText()
        view["firing_items"] = [x.strip() for x in self.sv["firing_items"].text().split(",") if x.strip()]
        view["weapon_idle"] = self.sv["weapon_idle"].currentText()
        view["mode"] = self.sv["mode"].currentText() if self.sv["mode"].currentText() in ("top", "25d") else ""
        view["show_name"] = self.sv["show_name"].isChecked()
        view["effects"] = self.sv["effects"].isChecked()
        self.show_status()

    def open_web_configurator(self):
        path = os.path.join(paths.ROOT, "tools", "sc_mfd_configurator.html")
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
        self.show_status("Opened %s in your browser. Save the database from there into %s." % (path, os.path.dirname(self.controller.ships.path or paths.config_dir())))

    def _widget_combo(self, row):
        wd = self.view_obj()["widgets"][row]
        wd["type"] = self.widget_table.cellWidget(row, 0).currentText()
        wd["field"] = self.widget_table.cellWidget(row, 1).currentText()
        wd["image_mode"] = self.widget_table.cellWidget(row, 5).currentText()
        if wd["type"] != "picture":
            wd.pop("image_mode", None)
        self.show_status()

    def _widget_cell_changed(self, row, col):
        if self.loading or not self.view_obj():
            return
        wd = self.view_obj()["widgets"][row]
        text = self.widget_table.item(row, col).text().strip()
        if col == 2:
            wd["label"] = text
            if not text:
                wd.pop("label")
        elif col == 3:
            wd["span"] = max(1, int(text)) if text.isdigit() else 1
        elif col == 4:
            wd["image"] = text
            if not text:
                wd.pop("image")

    def _view_cols_changed(self, value):
        if not self.loading and self.view_obj():
            self.view_obj()["cols"] = int(value)

    def _new_view(self):
        name = self._ask("New view", "View name:")
        if name and name not in self.config["views"]:
            self.config["views"][name] = {"cols": 2, "widgets": []}
            self.reload_all()
            self.view_list_box.setCurrentText(name)

    def _del_view(self):
        name = self.view_list_box.currentText()
        if name:
            del self.config["views"][name]
            self.reload_all()

    def _add_widget(self):
        if self.view_obj() is not None and self.catalog["items"]:
            self.view_obj()["widgets"].append({"type": "readout", "field": self.catalog["items"][0]["key"]})
            self._view_selected()

    def _del_widget(self):
        row = self.widget_table.currentRow()
        if self.view_obj() and row >= 0:
            del self.view_obj()["widgets"][row]
            self._view_selected()

    def _move_widget(self, step):
        row = self.widget_table.currentRow()
        ws = self.view_obj()["widgets"] if self.view_obj() else []
        if 0 <= row < len(ws) and 0 <= row + step < len(ws):
            ws[row], ws[row + step] = ws[row + step], ws[row]
            self._view_selected()
            self.widget_table.selectRow(row + step)

    def _view_preview(self):
        if not self.view_pic.isVisible():
            return
        img = self.controller.view_image(self.view_obj(), 420, 420, title=self.view_list_box.currentText())
        self.view_pic.setPixmap(QtGui.QPixmap.fromImage(pil_to_qimage(img)))

    # ------------------------------------------------------------ tab 3: telemetry items
    def _items_tab(self):
        self.items_list = QtWidgets.QListWidget()
        self.items_list.setFixedWidth(300)
        self.items_list.currentRowChanged.connect(self._item_selected)
        self.db_label = QtWidgets.QLabel("")
        self.db_label.setWordWrap(True)
        self.item_edit = QtWidgets.QPlainTextEdit()
        self.item_edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.item_note = QtWidgets.QLabel("")
        self.item_note.setWordWrap(True)
        help_label = QtWidgets.QLabel(ITEM_HELP)
        help_label.setWordWrap(True)
        btns = QtWidgets.QHBoxLayout()
        for text, slot in (("Apply changes", self._item_apply), ("Add new item", self._item_add), ("Remove item", self._item_remove),
                           ("Copy to my items", self._item_copy)):
            btns.addWidget(self._btn(text, slot))
        btns.addStretch(1)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.db_label)
        right.addWidget(help_label)
        right.addWidget(self.item_edit, 1)
        right.addWidget(self.item_note)
        right.addLayout(btns)
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(tab)
        lay.addWidget(self.items_list)
        lay.addLayout(right, 1)
        return tab

    def item_rows(self):
        """Your items first (by key), then every database item as '[db] key  label'."""
        db = self.catalog.get("db") or {}
        if hasattr(self, "db_label"):
            self.db_label.setText("Field database %s (%s): %s. It is read again at every start, so new bridge fields "
                                  "appear here on their own." % (db.get("db_version", "?"), db.get("origin", "?"), db.get("path", "?")))
        self.rows = [it for it in self.catalog["items"] if it.get("origin") != "db"] + \
                    [it for it in self.catalog["items"] if it.get("origin") == "db"]
        return [it["key"] if it.get("origin") != "db" else "[db] %s  %s" % (it["key"], it.get("label", "")) for it in self.rows]

    def _row_item(self, row):
        return self.rows[row] if 0 <= row < len(getattr(self, "rows", [])) else None

    def _user_index(self, key):
        for i, it in enumerate(self.catalog["user"]):
            if it["key"] == key:
                return i
        return -1

    def _item_selected(self, row):
        item = self._row_item(row)
        if item is None:
            return
        if item.get("origin") == "db":
            shown = {k: v for k, v in item.items() if k != "origin"}
            self.item_edit.setPlainText(json.dumps(shown, indent=1, ensure_ascii=False))
            self.item_edit.setReadOnly(True)
            self.item_note.setText("From the field database (read only). Buttons and views can use it as it is (value + unit), "
                                   "or press 'Copy to my items' to give it states, pictures, a format or a range.")
        else:
            self.item_edit.setPlainText(json.dumps(self.catalog["user"][self._user_index(item["key"])], indent=1, ensure_ascii=False))
            self.item_edit.setReadOnly(False)
            self.item_note.setText("")
        self.item_note.setStyleSheet("")

    def _catalog_changed(self, select_key=None):
        self.catalog, problems = cat.rebuild(self.catalog)
        self.controller.catalog = self.catalog
        self.controller.store.set_catalog(self.catalog)
        self.reload_all()
        if select_key is not None:
            for i, it in enumerate(self.rows):
                if it["key"] == select_key:
                    self.items_list.setCurrentRow(i)
                    break
        return problems

    def _note(self, text, ok):
        self.item_note.setText(text)
        self.item_note.setStyleSheet("color:%s;" % ("#208020" if ok else "#c00000"))

    def _item_apply(self):
        item_row = self._row_item(self.items_list.currentRow())
        if item_row is None or item_row.get("origin") == "db":
            self._note("Not applied: database items are read only (use 'Copy to my items').", False)
            return False
        idx = self._user_index(item_row["key"])
        try:
            item = cat.validate_item(json.loads(self.item_edit.toPlainText()))
            others = [it["key"] for i, it in enumerate(self.catalog["user"]) if i != idx]
            if item["key"] in others:
                raise cat.CatalogError("key %s is already used" % item["key"])
        except (ValueError, cat.CatalogError) as exc:
            self._note("Not applied: %s" % exc, False)
            return False
        self.catalog["user"][idx] = item
        self._catalog_changed(item["key"])
        self._note("Applied (press Save to keep it).", True)
        return True

    def _new_key(self, base):
        keys = {it["key"] for it in self.catalog["items"]}
        key, n = base, 1
        while key in keys:
            n += 1
            key = "%s_%d" % (base, n)
        return key

    def _item_add(self):
        item = dict(ITEM_TEMPLATE, key=self._new_key("new_item"))
        self.catalog["user"].append(item)
        self._catalog_changed(item["key"])

    def _item_copy(self):
        """A database field -> an item of yours that points at it (states from its named values)."""
        item = self._row_item(self.items_list.currentRow())
        fields = (self.catalog.get("_db") or {}).get("fields", [])
        field = next((f for f in fields if f.get("key") == (item or {}).get("key")), None)
        if field is None:
            self._note("Select a database field ([db] ev..id..) first.", False)
            return None
        new = cat.item_from_field(field, self._new_key(field.get("name") or field["key"].replace(".", "_")))
        self.catalog["user"].append(new)
        self._catalog_changed(new["key"])
        self._note("Copied as %s (press Save to keep it)." % new["key"], True)
        return new["key"]

    def _item_remove(self):
        item = self._row_item(self.items_list.currentRow())
        if item is None or item.get("origin") == "db":
            self._note("Database items cannot be removed here; they come from the bridge.", False)
            return
        del self.catalog["user"][self._user_index(item["key"])]
        self._catalog_changed()

    # ------------------------------------------------------------ tab 4: surfaces + settings
    def _surfaces_tab(self):
        self.surf_box = self._combo(self._surface_selected)
        self.s_name = QtWidgets.QLineEdit()
        self.s_type = self._combo(self._surface_edit, ("window", "deck"))
        self.s_enabled = QtWidgets.QCheckBox("Start this surface with the MFD")
        self.s_mode = self._combo(self._surface_edit, ("touch", "display"))
        self.s_layout = self._combo(self._surface_edit)
        self.s_screen = QtWidgets.QComboBox()
        self.s_screen.setEditable(True)
        self.s_screen.setToolTip("Monitor number, or part of its name (e.g. HDMI-A-2) so it is found again after re-plugging")
        self.s_fit = self._combo(self._surface_edit, ("square", "stretch"))
        self.s_rot = self._combo(self._surface_edit, ("0", "90", "180", "270"))
        self.s_cursor = QtWidgets.QCheckBox("Hide the mouse pointer over the window")
        self.s_where = self._combo(self._surface_edit, ("auto", "keys", "screen"))
        self.s_full = QtWidgets.QCheckBox("Full screen")
        self.s_top = QtWidgets.QCheckBox("Keep on top")
        self.s_serial = QtWidgets.QLineEdit()
        self.s_serial.setPlaceholderText("empty = first Stream Deck found")
        self.s_bright = QtWidgets.QSpinBox()
        self.s_bright.setRange(5, 100)
        self.s_enabled.setToolTip("Off = this surface is kept in your settings but not started. New surfaces start switched on.")
        self.s_type.setToolTip("deck = a Stream Deck; window = a window on a monitor or touch screen")
        self.s_mode.setToolTip("touch: pressing a button runs its action; display: shows only (for a screen you do not touch)")
        self.s_layout.setToolTip("Which button layout this surface shows. Decks: auto picks the layout that matches the key grid")
        self.s_full.setToolTip("Window fills the chosen monitor (frameless). Only for window surfaces")
        self.s_top.setToolTip("Window stays above other windows (the compositor may ignore this)")
        self.s_bright.setToolTip("Stream Deck backlight, 5-100 %")
        self.s_name.editingFinished.connect(self._surface_edit)
        self.s_serial.editingFinished.connect(self._surface_edit)
        self.s_screen.lineEdit().editingFinished.connect(self._surface_edit)
        self.s_screen.activated.connect(lambda _i: self._surface_edit())
        for w in (self.s_enabled, self.s_full, self.s_top, self.s_cursor):
            w.toggled.connect(lambda _v: self._surface_edit())
        self.s_bright.valueChanged.connect(lambda _v: self._surface_edit())
        top = QtWidgets.QHBoxLayout()
        for w in (QtWidgets.QLabel("Surface"), self.surf_box, self._btn("Add", self._add_surface), self._btn("Remove", self._del_surface)):
            top.addWidget(w)
        top.addStretch(1)
        intro = QtWidgets.QLabel(
            "A <b>surface</b> is one place the MFD draws its buttons and displays: a <b>Stream Deck</b> (type deck) or a "
            "<b>window</b> on a monitor or touch screen (type window). Each surface is independent: switch on only the ones "
            "you use (\"Start this surface with the MFD\"). After Save, a running MFD restarts its surfaces with the new "
            "settings within a few seconds (motion is not touched). Closing a window by hand hides only that window while a "
            "Stream Deck is in use; it comes back at the next restart (control window: Restart MFD).")
        intro.setWordWrap(True)
        form = QtWidgets.QFormLayout()
        form.addRow(intro)
        form.addRow(top)
        form.addRow("Name", self.s_name)
        form.addRow("Type", self.s_type)
        form.addRow("Mode (touch = buttons work, display = show only)", self.s_mode)
        form.addRow("Layout (deck: auto = match the key grid)", self.s_layout)
        form.addRow(self.s_enabled)
        form.addRow(QtWidgets.QLabel("<b>Window (touch screen or monitor)</b>"))
        form.addRow("Monitor (number or name)", self.s_screen)
        form.addRow("Grid shape (stretch = fill any screen shape)", self.s_fit)
        form.addRow("Rotate the picture (degrees)", self.s_rot)
        form.addRow(self.s_full)
        form.addRow(self.s_top)
        form.addRow(self.s_cursor)
        form.addRow(QtWidgets.QLabel("<b>Stream Deck</b>"))
        form.addRow("Central display on (auto = strip/info screen if the deck has one)", self.s_where)
        serialrow = QtWidgets.QHBoxLayout()
        serialrow.addWidget(self.s_serial)
        self.s_find = self._btn("Find Stream Deck…", self.find_deck)
        self.s_find.setToolTip("Look for Stream Decks now (after switching one on or plugging it in) and pick one")
        serialrow.addWidget(self.s_find)
        form.addRow("Stream Deck serial", serialrow)
        form.addRow("Stream Deck brightness", self.s_bright)
        form.addRow(QtWidgets.QLabel("<b>General</b>"))
        self.g_port = QtWidgets.QSpinBox()
        self.g_port.setRange(1024, 65535)
        self.g_backend = self._combo(self._settings_edit, ("auto", "uinput", "sendinput", "log"))
        self.g_tap = QtWidgets.QSpinBox()
        self.g_tap.setRange(10, 500)
        self.g_tap.setSuffix(" ms")
        self.g_auto = QtWidgets.QCheckBox("Switch pages automatically from a state item")
        self.g_auto_field = self._combo(self._settings_edit)
        self.g_auto_map = QtWidgets.QLineEdit()
        self.g_auto_map.setPlaceholderText("state=PAGE, state=PAGE   e.g.  foot=FOOT, pilot=FLIGHT")
        self.g_auto_map.editingFinished.connect(self._settings_edit)
        self.g_auto.toggled.connect(lambda _v: self._settings_edit())
        for w in (self.g_port, self.g_tap):
            w.valueChanged.connect(lambda _v: self._settings_edit())
        self.g_shipdb = QtWidgets.QLineEdit()
        self.g_shipdb.setPlaceholderText("empty = %s" % os.path.join(paths.config_dir(), "sc_mfd_shipdb.json"))
        self.g_shipdb.editingFinished.connect(self._settings_edit)
        shiprow = QtWidgets.QHBoxLayout()
        shiprow.addWidget(self.g_shipdb)
        shiprow.addWidget(self._btn("Browse…", self._browse_shipdb))
        self.g_tray = QtWidgets.QSpinBox()
        self.g_tray.setRange(0, 600)
        self.g_tray.setSuffix(" s  (0 = stays open)")
        self.g_tray.valueChanged.connect(lambda _v: self._settings_edit())
        form.addRow("Telemetry port (this PC only, 127.0.0.1)", self.g_port)
        form.addRow("Keyboard output (log = send nothing)", self.g_backend)
        form.addRow("Key tap length", self.g_tap)
        form.addRow(self.g_auto)
        form.addRow("Item", self.g_auto_field)
        form.addRow("State to page", self.g_auto_map)
        form.addRow("Ship database (ship views)", shiprow)
        form.addRow("Trays close by themselves after", self.g_tray)
        tab = QtWidgets.QWidget()
        tab.setLayout(form)
        return tab

    def surface_obj(self):
        idx = self.surf_box.currentIndex()
        return self.config["surfaces"][idx] if 0 <= idx < len(self.config["surfaces"]) else None

    def _surface_selected(self):
        surf = self.surface_obj()
        self.loading = True
        self._fill(self.s_layout, ["auto"] + list(self.config["layouts"]), (surf or {}).get("layout", "auto"))
        if surf:
            self.s_name.setText(surf.get("name", ""))
            self.s_type.setCurrentText(surf.get("type", "window"))
            self.s_enabled.setChecked(bool(surf.get("enabled")))
            self.s_mode.setCurrentText(surf.get("mode", "touch"))
            self.s_screen.clear()
            self.s_screen.addItems(screen_list())
            self.s_screen.setEditText(str(surf.get("screen", 0)))
            self.s_fit.setCurrentText(surf.get("fit", "square"))
            self.s_rot.setCurrentText(str(surf.get("rotation", 0)))
            self.s_cursor.setChecked(bool(surf.get("hide_cursor")))
            self.s_where.setCurrentText(surf.get("display_on", "auto"))
            self.s_full.setChecked(bool(surf.get("fullscreen")))
            self.s_top.setChecked(bool(surf.get("on_top")))
            self.s_serial.setText(surf.get("serial", ""))
            self.s_bright.setValue(int(surf.get("brightness", 60)))
        self.loading = False
        self._surface_kind_ui()

    WINDOW_ONLY = ("s_screen", "s_fit", "s_rot", "s_full", "s_top", "s_cursor")
    DECK_ONLY = ("s_where", "s_serial", "s_bright", "s_find")

    def _surface_kind_ui(self):
        """Window settings only for windows, Stream Deck settings only for decks (a deck has no
        full screen or monitor; a window has no serial)."""
        deck = self.s_type.currentText() == "deck"
        for names, on, why in ((self.WINDOW_ONLY, not deck, "Only for window surfaces (touch screen or monitor)"),
                               (self.DECK_ONLY, deck, "Only for Stream Deck surfaces")):
            for name in names:
                w = getattr(self, name)
                w.setEnabled(on)
                if w.property("tip_on") is None:
                    w.setProperty("tip_on", w.toolTip())
                w.setToolTip(w.property("tip_on") if on else why)

    def _surface_edit(self):
        surf = self.surface_obj()
        if self.loading or not surf:
            return
        surf.update({"name": self.s_name.text().strip() or "surface", "type": self.s_type.currentText(),
                     "enabled": self.s_enabled.isChecked(), "mode": self.s_mode.currentText(),
                     "layout": self.s_layout.currentText(), "screen": self._screen_value(),
                     "fit": self.s_fit.currentText(), "rotation": int(self.s_rot.currentText()),
                     "hide_cursor": self.s_cursor.isChecked(), "display_on": self.s_where.currentText(),
                     "fullscreen": self.s_full.isChecked(), "on_top": self.s_top.isChecked(),
                     "serial": self.s_serial.text().strip(), "brightness": self.s_bright.value()})
        self.surf_box.setItemText(self.surf_box.currentIndex(), surf["name"])
        self._surface_kind_ui()
        self.show_status()

    def find_deck(self):
        """Look for Stream Decks now; pick one for this surface (its serial). Nothing found: say why it
        may be and offer Retry."""
        while True:
            found = deck_report()
            if found["decks"]:
                break
            if not ask_retry(self, found["message"]):
                return False
        usable = [d for d in found["decks"] if not d["problem"]]
        lines = ["%s  serial %s" % (d["text"], d["serial"]) if not d["problem"] else
                 "%s (cannot open it: %s)" % (d["text"], d["problem"]) for d in found["decks"]]
        if not usable:
            QtWidgets.QMessageBox.warning(self, "Stream Deck in use", "Found, but it could not be opened:\n\n%s\n\n%s" % (
                "\n".join(lines), IN_USE_HINT))
            return False
        names = ["%s  serial %s" % (d["text"], d["serial"]) for d in usable] + ["(any deck: leave the serial empty)"]
        choice, ok = QtWidgets.QInputDialog.getItem(self, "Stream Deck found", "\n".join(lines) + "\n\nUse for this surface:",
                                                    names, 0, False)
        if not ok:
            return False
        idx = names.index(choice)
        self.s_serial.setText(usable[idx]["serial"] if idx < len(usable) else "")
        self._surface_edit()
        self.show_status("Stream Deck set for surface %r: %s (Save to keep it)" % (self.s_name.text(), choice))
        return True

    def _screen_value(self):
        """'1: HDMI-A-2 1024x600' (picked from the list) -> 'HDMI-A-2'; a typed number stays a number."""
        text = self.s_screen.currentText().strip()
        if ":" in text and text.split(":")[0].isdigit():
            parts = text.split(":", 1)[1].split()
            return parts[0] if parts else int(text.split(":")[0])
        return int(text) if text.isdigit() else (text or 0)

    def _add_surface(self):
        self.config["surfaces"].append({"name": "Surface %d" % (len(self.config["surfaces"]) + 1), "type": "window", "enabled": True,
                                        "mode": "touch", "layout": next(iter(self.config["layouts"])), "screen": 0,
                                        "fullscreen": False, "width": 720, "height": 720})
        self.reload_all()
        self.surf_box.setCurrentIndex(len(self.config["surfaces"]) - 1)
        self.show_status("New surface added and switched on (\"Start this surface with the MFD\"); Save, and a running MFD opens it within a few seconds.")

    def _del_surface(self):
        idx = self.surf_box.currentIndex()
        if idx >= 0:
            del self.config["surfaces"][idx]
            self.reload_all()

    def _load_settings(self):
        self.loading = True
        keys = self.config.setdefault("keys", {})
        auto = self.config.setdefault("auto_page", {})
        self.g_port.setValue(int(self.config.get("port", 61704)))
        self.g_backend.setCurrentText(keys.get("backend", "auto"))
        self.g_tap.setValue(int(keys.get("tap_ms", 60)))
        self.g_auto.setChecked(bool(auto.get("enabled")))
        self._fill(self.g_auto_field, [it["key"] for it in self.catalog["items"] if it["kind"] == "state"], auto.get("field"))
        self.g_auto_map.setText(", ".join("%s=%s" % kv for kv in (auto.get("map") or {}).items()))
        self.g_shipdb.setText(self.config.get("ships_db", ""))
        self.g_tray.setValue(int(self.config.get("tray_timeout_s", 10) or 0))
        self.loading = False

    def _settings_edit(self):
        if self.loading:
            return
        self.config["port"] = self.g_port.value()
        self.config["keys"] = {"backend": self.g_backend.currentText(), "tap_ms": self.g_tap.value()}
        mapping = {}
        for part in self.g_auto_map.text().split(","):
            state, sep, page = part.partition("=")
            if sep and state.strip() and page.strip():
                mapping[state.strip()] = page.strip()
        self.config["auto_page"] = {"enabled": self.g_auto.isChecked(), "field": self.g_auto_field.currentText(), "map": mapping}
        self.config["ships_db"] = self.g_shipdb.text().strip()
        self.config["tray_timeout_s"] = self.g_tray.value()
        self.controller.ships.checked = -1e9      # pick the database up again now

    def _browse_shipdb(self):
        path, _f = QtWidgets.QFileDialog.getOpenFileName(self, "Ship database", paths.config_dir(), "Ship database (*.json)")
        if path:
            self.g_shipdb.setText(path)
            self._settings_edit()

    def open_logs(self):
        from .logviewer import LogViewer
        self._logs = LogViewer()
        self._logs.resize(1000, 640)
        self._logs.show()

    # ------------------------------------------------------------ save
    def save(self):
        before = json.loads(self.saved)[0]
        try:
            cat.save_items(self.fields_path, self.catalog)
            cfg.save(self.layout_path, self.config)
            with open(self.layout_path, "r", encoding="utf-8-sig") as fh:
                back = json.load(fh)
            with open(self.fields_path, "r", encoding="utf-8-sig") as fh:
                items_back = json.load(fh).get("items")
        except (OSError, ValueError) as exc:
            self.show_status("NOT saved: %s" % exc)
            print("configurator: NOT saved: %s" % exc, flush=True)
            return False
        wanted = json.loads(json.dumps(self.config, default=str))
        if back != wanted or items_back != json.loads(json.dumps(self.catalog.get("user", []), default=str)):
            self.show_status("Saved, but the file read back is different from the settings shown: %s" % self.layout_path)
            print("configurator: saved %s but it reads back different" % self.layout_path, flush=True)
            return False
        self.saved = self.snapshot()
        changed = config_changes(before, wanted)
        print("configurator: saved %s (checked)%s" % (self.layout_path, (": " + "; ".join(changed)) if changed else ": no setting changed"),
              flush=True)
        probs = self.problems()
        running = mfd_running()
        self.show_status("Saved and checked: %s%s%s" % (
            os.path.dirname(self.layout_path),
            (" — the running MFD uses the new settings within a few seconds" if running else ""),
            (" (with %d problem(s): %s)" % (len(probs), probs[0])) if probs else ""))
        return True

    def closeEvent(self, event):
        if self.dirty():
            answer = self.close_answer
            if answer is None:
                box = QtWidgets.QMessageBox.question(
                    self, "Unsaved changes", "Save the changes before closing?",
                    QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
                answer = {QtWidgets.QMessageBox.Save: "save", QtWidgets.QMessageBox.Discard: "discard"}.get(box, "cancel")
            if answer == "cancel" or (answer == "save" and not self.save()):
                event.ignore()
                return
        if self.demo:
            self.demo.running = False
        event.accept()


IN_USE_HINT = ("Only one program can use a Stream Deck at a time. If the MFD is running it already has the deck "
               "(that is fine: it shows your saved settings). Otherwise close other Stream Deck software, or check the "
               "udev rule (install/sc_mfd_install.py plan).")


def deck_report():
    """-> {"decks": [...find_decks records], "message": text when none is found}."""
    if not surface_deck.library_ok():
        return {"decks": [], "message": "The Stream Deck module (python StreamDeck, Arch package python-elgato-streamdeck) "
                                        "is not installed for this Python, so no deck can be found. "
                                        "install/sc_mfd_install.py plan shows how to add it."}
    decks = surface_deck.find_decks()
    return {"decks": decks, "message": "" if decks else (
        "No Stream Deck found.\n\n- Is it switched on and plugged in (USB, not through an unpowered hub)?\n"
        "- After plugging it in, wait a few seconds, then Retry.\n"
        "- No access: the udev rule (install/sc_mfd_install.py plan).\n\n"
        "Your settings can still be edited and saved without the deck. A running MFD finds the deck by itself "
        "when it is switched on.")}


def ask_retry(parent, message):
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, "No Stream Deck found", message,
                                QtWidgets.QMessageBox.Retry | QtWidgets.QMessageBox.Cancel, parent)
    box.setDefaultButton(QtWidgets.QMessageBox.Retry)
    return box.exec() == QtWidgets.QMessageBox.Retry


def startup_deck_check(win):
    """At start: a Stream Deck surface is switched on in the settings but no deck is found -> say so,
    with Retry. Decks that exist but are in use (the running MFD has them) are fine."""
    want = [s for s in win.config.get("surfaces", []) if s.get("type") == "deck" and s.get("enabled")]
    if not want:
        return True
    while True:
        if not surface_deck.library_ok():
            QtWidgets.QMessageBox.warning(win, "Stream Deck module missing", deck_report()["message"])
            return False
        if surface_deck.list_decks():
            win.show_status("Stream Deck found (%d)." % len(surface_deck.list_decks()))
            return True
        if not ask_retry(win, deck_report()["message"]):
            win.show_status("No Stream Deck found: settings can still be edited; Surfaces > Find Stream Deck… looks again.")
            return False


def config_changes(old, new, where="", out=None, limit=20):
    """-> short list of what differs ("surfaces[Stream Deck].fullscreen: False -> True")."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new), key=str):
            if old.get(k) != new.get(k):
                if k in old and k in new:
                    config_changes(old[k], new[k], "%s.%s" % (where, k) if where else str(k), out, limit)
                else:
                    out.append("%s %s" % ("added" if k in new else "removed", "%s.%s" % (where, k) if where else k))
    elif isinstance(old, list) and isinstance(new, list) and all(isinstance(x, dict) and "name" in x for x in old + new) \
            and len({x["name"] for x in old}) == len(old) and len({x["name"] for x in new}) == len(new):
        o, n = {x["name"]: x for x in old}, {x["name"]: x for x in new}
        for name in list(o) + [k for k in n if k not in o]:
            label = "%s[%s]" % (where, name)
            if name not in n or name not in o:
                out.append("%s %s" % ("added" if name in n else "removed", label))
            elif o[name] != n[name]:
                config_changes(o[name], n[name], label, out, limit)
    elif old != new:
        short = lambda v: (json.dumps(v)[:40] + "…") if len(json.dumps(v)) > 41 else json.dumps(v)  # noqa: E731
        out.append("%s: %s -> %s" % (where, short(old), short(new)))
    return out[:limit]


def mfd_running():
    from . import procs
    return procs.running()


UI_STATE = ("sc-mfd", "configurator")


def show_problem(parent, level, advice, detail):
    """A plain-English message box for an error in the configurator (crash log UI hook)."""
    box = QtWidgets.QMessageBox(parent)
    box.setIcon(QtWidgets.QMessageBox.Critical if level == "crash" else QtWidgets.QMessageBox.Warning)
    box.setWindowTitle("SC MFD - " + ("crash" if level == "crash" else "problem"))
    box.setText("<b>%s</b>" % advice["title"].replace("<", "&lt;"))
    steps = "".join("<li>%s</li>" % s.replace("<", "&lt;") for s in advice["steps"])
    box.setInformativeText("%s%s" % (advice["meaning"].replace("<", "&lt;"), ("<br><br>What to try:<ol>%s</ol>" % steps) if steps else ""))
    box.setDetailedText(detail + "\n\nA log of this run is saved in %s when the configurator closes." % crashlog.log_dir())
    box.setModal(False)
    box.show()
    return box


def run_editor(config, catalog, layout_path=None, fields_path=None):
    import sys
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    win = Editor(config, catalog, layout_path, fields_path)
    win.resize(1150, 760)
    ui = QtCore.QSettings(*UI_STATE)
    tabs = win.centralWidget().findChild(QtWidgets.QTabWidget)
    try:                                   # open where you left off: same tab, same surface
        tabs.setCurrentIndex(int(ui.value("tab", 0)))
        name = ui.value("surface", "")
        if name and win.surf_box.findText(name) >= 0:
            win.surf_box.setCurrentIndex(win.surf_box.findText(name))
    except (TypeError, ValueError):
        pass
    app.aboutToQuit.connect(lambda: (ui.setValue("tab", tabs.currentIndex()), ui.setValue("surface", win.surf_box.currentText())))
    win.show()
    QtCore.QTimer.singleShot(400, lambda: startup_deck_check(win))
    rl = crashlog.current()
    if rl is not None:
        rl.ui_hook = lambda level, advice, detail: win._boxes.append(show_problem(win, level, advice, detail))
    crashlog.QT_LOOP["running"] = True
    try:
        return app.exec()
    finally:
        crashlog.QT_LOOP["running"] = False
        if rl is not None:
            rl.ui_hook = None
