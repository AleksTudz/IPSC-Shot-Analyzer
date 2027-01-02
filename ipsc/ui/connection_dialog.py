"""Help ▸ Check the connection: can match details be fetched from here?"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from .. import applog, connection, ssi_public
from ..i18n import tr as _tr
from .ssi_dialog import Last
from .update_dialog import Ask

GOOD, AMBER, BAD, DIM = "#7fb069", "#d8b15d", "#ff8a80", "#9aa0a8"


class ConnectionDialog(QDialog):
    def __init__(self, parent=None, check=connection.check):
        super().__init__(parent)
        self.setWindowTitle(_tr("Check the connection"))
        self.setMinimumWidth(600)
        self.check, self.ask, self.answer = check, None, None
        v = QVBoxLayout(self)
        say = QLabel(_tr("Reads a match from Shoot'n Score It, the same way as when you fetch results. Nothing in your stage is "
                         "changed."))
        say.setWordWrap(True)
        v.addWidget(say)
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr("Match link")))
        self.url = QLineEdit(Last().url)
        self.url.setPlaceholderText(_tr("Leave empty to try with an older match"))
        self.url.returnPressed.connect(self.start)
        row.addWidget(self.url, 1)
        self.b_check = QPushButton(_tr("Check"))
        self.b_check.clicked.connect(self.start)
        row.addWidget(self.b_check)
        v.addLayout(row)
        self.head = QLabel()
        self.head.setWordWrap(True)
        self.head.setTextFormat(Qt.PlainText)
        v.addWidget(self.head)
        self.grid = QGridLayout()
        self.grid.setColumnStretch(2, 1)
        self.grid.setHorizontalSpacing(14)
        v.addLayout(self.grid)
        v.addStretch(1)
        end = QHBoxLayout()
        end.addStretch(1)
        close = QPushButton(_tr("Close"))
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        end.addWidget(close)
        v.addLayout(end)
        self.start()

    def _clear(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()

    def _tell(self, text, colour=""):
        self.head.setText(text)
        self.head.setStyleSheet(f"font-weight: 600; color: {colour};" if colour else "")

    def start(self):
        if self.ask is not None:
            return
        self._clear()
        self.b_check.setEnabled(False)
        self._tell(_tr("Checking…"))
        url = self.url.text()
        self.ask = Ask(lambda: self.check(url), self)
        self.ask.done.connect(self._got)
        self.ask.start()

    def _got(self, a, error):
        self.ask, self.answer = None, a
        self.b_check.setEnabled(True)
        if error is not None:                           # not a match link
            if not isinstance(error, ssi_public.SSIError):
                applog.error("the connection check failed: %r", error)
            return self._tell(str(error), BAD)
        (applog.info if a.ok else applog.warn)("connection check: %s. %s%s", "works" if a.ok else "doesn't work", "; ".join(
            f"{s.name}: {'yes' if s.ok else 'not checked' if s.ok is None else 'no'}" for s in a.steps), f" ({a.detail})" if a.detail else "")
        self._tell(a.say, GOOD if all(s.ok for s in a.steps) else AMBER if a.ok else BAD)
        for i, s in enumerate(a.steps):
            word, colour = ((_tr("Works"), GOOD) if s.ok else (_tr("Not checked"), DIM) if s.ok is None else
                            (s.word or _tr("Doesn't work"), BAD))
            for k, text in enumerate((s.name, word, s.say)):
                lab = QLabel(text)
                lab.setTextFormat(Qt.PlainText)         # a match's name comes from the internet
                lab.setAlignment(Qt.AlignTop | Qt.AlignLeft)
                if k == 1:
                    lab.setStyleSheet(f"color: {colour}; font-weight: 600;")
                if k == 2:
                    lab.setWordWrap(True)
                    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)       # the file to allow, to copy
                self.grid.addWidget(lab, i, k)
