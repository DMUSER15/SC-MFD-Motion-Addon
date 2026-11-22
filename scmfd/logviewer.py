"""A small window that lists the crash and error logs (sc_mfd.py logs window; menu "Star Citizen - MFD Error Logs")."""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from . import crashlog, paths


class LogViewer(QtWidgets.QWidget):
    def __init__(self, folder=None):
        super().__init__()
        self.folder = folder or crashlog.log_dir()
        self.setWindowTitle("SC MFD - crash and error logs")
        self.list = QtWidgets.QListWidget()
        self.list.currentRowChanged.connect(self.show_log)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        buttons = QtWidgets.QHBoxLayout()
        for label, slot in (("Refresh", self.refresh), ("Open folder", self.open_folder), ("Copy this log", self.copy_log)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        buttons.addStretch(1)
        split = QtWidgets.QSplitter()
        split.addWidget(self.list)
        split.addWidget(self.text)
        split.setSizes([320, 780])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.note)
        lay.addWidget(split, 1)
        lay.addLayout(buttons)
        self.paths = []
        self.refresh()

    def refresh(self):
        self.paths = [p for p, _t in crashlog.list_logs(self.folder)]
        self.list.clear()
        for p in self.paths:
            self.list.addItem("%s\n%s" % (os.path.basename(p)[:19].replace("_", "  "), crashlog.log_title(p)))
        self.note.setText("Folder: %s  -  only runs with a crash or an error are kept, the %d newest." % (self.folder, crashlog.KEEP)
                          if self.paths else "No crash or error logs yet in %s." % self.folder)
        if self.paths:
            self.list.setCurrentRow(0)
        else:
            self.text.setPlainText("")

    def show_log(self, row):
        if 0 <= row < len(self.paths):
            try:
                with open(self.paths[row], "r", encoding="utf-8", errors="replace") as fh:
                    self.text.setPlainText(fh.read())
            except OSError as exc:
                self.text.setPlainText("cannot read %s: %s" % (self.paths[row], exc))

    def copy_log(self):
        QtWidgets.QApplication.clipboard().setText(self.text.toPlainText())

    def open_folder(self):
        os.makedirs(self.folder, exist_ok=True)
        if paths.WIN:
            os.startfile(self.folder)  # noqa: S606
        else:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.folder))


def run_viewer(folder=None):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    win = LogViewer(folder)
    win.resize(1100, 700)
    win.show()
    return app.exec()
