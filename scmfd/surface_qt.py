"""Window surfaces (PySide6): touch screen (interactive) and separate monitor (display only)."""
import time

from PySide6 import QtCore, QtGui, QtWidgets

from . import config as cfg, core


def pil_to_qimage(img):
    data = img.tobytes("raw", "RGB")
    qimg = QtGui.QImage(data, img.width, img.height, img.width * 3, QtGui.QImage.Format_RGB888)
    qimg._keep = data  # the buffer must outlive the QImage
    return qimg


def find_screen(spec):
    """A monitor by number or by (part of) its name, e.g. 1 or "HDMI-A-2"; else the primary one."""
    screens = QtGui.QGuiApplication.screens()
    text = str(spec if spec is not None else "").strip()
    if text.isdigit() and int(text) < len(screens):
        return screens[int(text)]
    if text and not text.isdigit():
        for screen in screens:
            names = (screen.name(), screen.model() or "", screen.manufacturer() or "")
            if any(text.lower() in n.lower() for n in names if n):
                return screen
    return QtGui.QGuiApplication.primaryScreen()


def screen_list():
    """-> ["0: DP-1 3840x1600", ...] for the configurator."""
    out = []
    for i, screen in enumerate(QtGui.QGuiApplication.screens()):
        geo = screen.geometry()
        out.append("%d: %s %dx%d" % (i, screen.name(), geo.width(), geo.height()))
    return out


class MfdWindow(QtWidgets.QWidget):
    """One window surface. Works on any monitor or touch screen: the grid adapts to the window
    (fit square / stretch), the picture can be rotated for displays mounted sideways."""

    def __init__(self, controller, surf):
        super().__init__()
        self.controller = controller
        self.surf = surf
        self.touch = surf.get("mode", "touch") != "display"
        self.fit = surf.get("fit", "square")
        self.rotation = cfg.as_int(surf.get("rotation", 0) or 0, 0) % 360
        if self.rotation not in (0, 90, 180, 270):
            self.rotation = 0
        self.state = controller.add_surface(surf.get("name", "window"), surf["layout"], interactive=self.touch)
        self.setWindowTitle("SC MFD - %s" % surf.get("name", ""))
        flags = QtCore.Qt.Window
        if self.touch:
            # keep keyboard focus in the game when a button is touched (the compositor may ignore this)
            flags |= QtCore.Qt.WindowDoesNotAcceptFocus
        if surf.get("on_top"):
            flags |= QtCore.Qt.WindowStaysOnTopHint
        if surf.get("fullscreen"):
            flags |= QtCore.Qt.FramelessWindowHint
        self.setWindowFlags(flags)
        self.setAttribute(QtCore.Qt.WA_OpaquePaintEvent)
        self.setAttribute(QtCore.Qt.WA_AcceptTouchEvents)
        self.setStyleSheet("background: black;")
        if surf.get("hide_cursor"):
            self.setCursor(QtCore.Qt.BlankCursor)
        self.resize(cfg.as_int(surf.get("width", 720), 720, 50, 16384), cfg.as_int(surf.get("height", 720), 720, 50, 16384))
        self._touch_seen = 0.0
        self._down_cell = None
        self.closing = False        # set by the MFD itself when it ends; a close by the person is logged

    def closeEvent(self, event):
        if not self.closing:
            print("MFD: window %r was closed (the Stream Deck and the rest of the MFD keep running if any are in use)"
                  % self.surf.get("name", ""), flush=True)
        super().closeEvent(event)

    def show_on_screen(self):
        screen = find_screen(self.surf.get("screen", 0))
        geo = screen.geometry()
        self.setGeometry(geo.x() + max(0, (geo.width() - self.width()) // 2),
                         geo.y() + max(0, (geo.height() - self.height()) // 2), self.width(), self.height())
        self.show()
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        if self.surf.get("fullscreen"):
            self.setGeometry(geo)
            self.showFullScreen()

    def refresh(self):
        self.update()

    def paintEvent(self, _event):
        try:
            img = core.frame_image(self.controller, self.state, self.width(), self.height(), self.fit, self.rotation)
        except Exception as exc:  # noqa: BLE001  never an exception out of a Qt paint (N1 in 0.4.8)
            self.controller.draw_failed(exc, "window %s" % self.surf.get("name", ""))
            from . import render
            img = render.render_error(self.width(), self.height())
        painter = QtGui.QPainter(self)
        painter.drawImage(0, 0, pil_to_qimage(img))
        if self.controller.key_problem and self.touch:
            painter.setPen(QtGui.QColor("#ffb000"))
            painter.drawText(self.rect().adjusted(6, 4, -6, -4), QtCore.Qt.AlignBottom | QtCore.Qt.AlignLeft,
                             "KEYS OFF: " + self.controller.key_problem)
        painter.end()

    def press_at(self, x, y):
        """A touch or click at window position x, y. -> the cell pressed, or None."""
        if not self.touch:
            return None
        w, h = self.width(), self.height()
        x, y = core.unrotate(x, y, w, h, self.rotation)
        if self.rotation in (90, 270):
            w, h = h, w
        cell = core.cell_at(self.state.layout, w, h, x, y, self.fit, overlay=self.controller.overlay_cells(self.state))
        if cell == "display":
            return None
        if cell and self.controller.press(self.state, cell):
            self.update()
        self._down_cell = cell
        return cell

    def release_at(self):
        """The finger / mouse button went up: let go of a held ("mirror") key."""
        cell, self._down_cell = self._down_cell, None
        if cell and self.controller.release(self.state, cell):
            self.update()

    def event(self, ev):
        # real touch screens: act on the first finger down; ignore the mouse click the system may add
        if ev.type() == QtCore.QEvent.TouchBegin:
            points = ev.points()
            if points:
                pos = points[0].position()
                self._touch_seen = time.monotonic()
                self.press_at(pos.x(), pos.y())
            ev.accept()
            return True
        if ev.type() in (QtCore.QEvent.TouchEnd, QtCore.QEvent.TouchCancel):
            self.release_at()
            ev.accept()
            return True
        if ev.type() == QtCore.QEvent.TouchUpdate:
            ev.accept()
            return True
        return super().event(ev)

    def mousePressEvent(self, event):
        if time.monotonic() - self._touch_seen < 0.5:
            return
        pos = event.position()
        self.press_at(pos.x(), pos.y())

    def mouseReleaseEvent(self, event):
        if time.monotonic() - self._touch_seen < 0.5:
            return
        self.release_at()

    def keyPressEvent(self, event):
        """Esc / Q close this window only (bug fix B8: they ended the whole MFD, the Stream Deck too).
        With no Stream Deck in use the MFD still ends when its last window closes. Ctrl+Q ends the MFD."""
        if event.key() == QtCore.Qt.Key_Q and event.modifiers() & QtCore.Qt.ControlModifier:
            QtWidgets.QApplication.quit()
        elif event.key() in (QtCore.Qt.Key_Escape, QtCore.Qt.Key_Q):
            self.close()
        else:
            super().keyPressEvent(event)
