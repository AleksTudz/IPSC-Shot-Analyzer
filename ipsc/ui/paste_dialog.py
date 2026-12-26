"""Paste a stage's scores, copied from the Shoot'n Score It stage page in your own browser.

The app does not fetch that page - the site's robots.txt disallows it to automated clients (see
ipsc/ssi_public.py). Opening it yourself and copying the table is a different thing entirely, and
this dialog is where that text lands.
"""
from __future__ import annotations

import webbrowser
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout)

from ..i18n import tr as _tr
from .. import ssi_paste

HELP = (_tr("Open the stage page on shootnscoreit.com, select the Scores table and copy it, then paste it "
        "below. The app doesn't read that page itself - the site asks automated clients to stay off it - "
        "so this is your copy, pasted in by hand."))


class PasteScoresDialog(QDialog):
    """Pick one shooter's row out of a pasted stage table."""

    def __init__(self, parent=None, first: str = "", last: str = "", stage_url: str = ""):
        super().__init__(parent)
        self.setWindowTitle(_tr("Paste stage scores"))
        self.setMinimumWidth(680)
        self.first, self.last = first, last
        self.rows: List[ssi_paste.PastedRow] = []
        self.row: Optional[ssi_paste.PastedRow] = None
        self.rounds: Optional[int] = None

        lay = QVBoxLayout(self)
        tip = QLabel(HELP)
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#9ab")
        lay.addWidget(tip)

        top = QHBoxLayout()
        self.url = QLineEdit(stage_url)
        self.url.setPlaceholderText("https://shootnscoreit.com/event/stage/24/105194/")
        self.url.setToolTip(_tr("The stage page. Opens in your own browser - the app never fetches it."))
        openb = QPushButton(_tr("Open in browser"))
        openb.clicked.connect(self._open)
        pasteb = QPushButton(_tr("Paste from clipboard"))
        pasteb.clicked.connect(self._from_clipboard)
        top.addWidget(self.url, 1)
        top.addWidget(openb)
        top.addWidget(pasteb)
        lay.addLayout(top)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(_tr("Paste the Scores table here…"))
        self.text.setMinimumHeight(150)
        self.text.textChanged.connect(self._reparse)
        lay.addWidget(self.text, 1)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)

        self.list = QListWidget()
        self.list.setMinimumHeight(140)
        self.list.currentRowChanged.connect(self._chose)
        lay.addWidget(self.list, 1)

        self.set_rounds = QCheckBox(_tr("Also set the stage minimum from this page"))
        self.set_rounds.setVisible(False)
        lay.addWidget(self.set_rounds)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._reparse()

    # --- helpers ---------------------------------------------------------
    def _open(self):
        u = self.url.text().strip()
        if u.startswith("http://") or u.startswith("https://"):
            webbrowser.open(u)
        else:
            self.note.setStyleSheet("color:#e96")
            self.note.setText(_tr("That doesn't look like a web address."))

    def _from_clipboard(self):
        cb = QGuiApplication.clipboard()
        if cb is not None:
            self.text.setPlainText(cb.text())

    def _reparse(self):
        raw = self.text.toPlainText()
        self.rows = ssi_paste.parse_scores(raw)
        self.rounds = ssi_paste.parse_rounds(raw)
        self.list.clear()
        for r in self.rows:
            QListWidgetItem(r.label(), self.list)
        if not raw.strip():
            self.note.setStyleSheet("color:#9ab")
            self.note.setText(_tr("Nothing pasted yet."))
        elif not self.rows:
            self.note.setStyleSheet("color:#e96")
            self.note.setText(_tr("No score rows found in that text. Copy the whole Scores table, including "
                              "the A / C / D columns, and paste it again."))
        else:
            self.note.setStyleSheet("color:#7c7")
            who = ssi_paste.pick(self.rows, self.first, self.last)
            n = len(self.rows)
            msg = _tr("Found {0} {0|shooter|shooters}.", n)
            if who is not None:
                msg += _tr(" Picked {0} by name — change it below if that's wrong.", who.name)
            else:
                msg += _tr(" Choose the right row below.")
            self.note.setText(msg)
            self.list.setCurrentRow(self.rows.index(who) if who is not None else 0)
        if self.rounds:
            self.set_rounds.setText(_tr("Also set the stage minimum to {0} rounds", self.rounds))
            self.set_rounds.setChecked(True)
        self.set_rounds.setVisible(bool(self.rounds))
        self._chose(self.list.currentRow())

    def _chose(self, i: int):
        self.row = self.rows[i] if 0 <= i < len(self.rows) else None
        ok = self.buttons.button(QDialogButtonBox.Ok)
        if ok is not None:
            ok.setEnabled(self.row is not None)

    # --- result ----------------------------------------------------------
    def min_shots(self) -> Optional[int]:
        return self.rounds if (self.rounds and self.set_rounds.isChecked()) else None
