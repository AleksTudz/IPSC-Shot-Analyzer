"""'Fetch from Shoot'n Score It' – paste a match link, pick shooter and stage, get the results."""
from __future__ import annotations

import html
import json
import os
import traceback
import urllib.error
from typing import Callable, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

from ..i18n import tr as _tr
from .. import applog, ssi_public
from ..folders import data_dir

SETTINGS_FILE = "shootnscoreit.json"


class Last:
    """The match link used last, and who was picked in it."""

    def __init__(self):
        self.path = data_dir() / SETTINGS_FILE
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            applog.quiet("the last match link couldn't be read")
            d = {}
        self.rest = d if isinstance(d, dict) else {}
        self.url = str(self.rest.get("last_match_url") or "")
        self.picked = dict(self.rest.get("last_competitor") or {})

    def save(self):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({**self.rest, "last_match_url": self.url, "last_competitor": self.picked}, indent=1),
                           encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            applog.quiet("the last match link couldn't be saved")


class _Job(QThread):
    ok = Signal(object)
    failed = Signal(object)

    def __init__(self, fn: Callable, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.ok.emit(self.fn())
        except Exception as e:  # noqa: BLE001 – shown to the user
            self.failed.emit(e)


class SSIImportDialog(QDialog):
    """After exec(): .match, .stage, .public_row and .public_rows hold the chosen result."""

    def __init__(self, first_name: str = "", last_name: str = "", parent=None,
                 public: Optional[ssi_public.PublicClient] = None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Fetch results from Shoot'n Score It"))
        self.setMinimumWidth(640)
        self.last = Last()
        self.want_name = (first_name.strip().casefold(), last_name.strip().casefold())
        self.match = self.stage = None
        self.public_client = public or ssi_public.PublicClient()
        self.public_row: Optional[ssi_public.PublicRow] = None
        self.public_rows: list = []          # everyone on the stage, for working out placings
        self._jobs = []

        lay = QVBoxLayout(self)
        say = QLabel(_tr("Fills in time, points, hit factor and placing from the match's public results. For the hits, use "
                         "“Paste scores from the stage page…”."))
        say.setWordWrap(True)
        lay.addWidget(say)
        box = QGroupBox(_tr("Match"))
        g = QFormLayout(box)
        r = QHBoxLayout()
        self.url = QLineEdit(self.last.url)
        self.url.setPlaceholderText("https://shootnscoreit.com/event/22/12345/")
        self.b_fetch = QPushButton(_tr("Fetch match"))
        self.b_fetch.clicked.connect(self.fetch_match)
        r.addWidget(self.url, 1)
        r.addWidget(self.b_fetch)
        g.addRow(_tr("Match link"), r)
        self.match_lbl = QLabel("")
        self.match_lbl.setWordWrap(True)
        g.addRow("", self.match_lbl)
        self.comp = QComboBox()
        self.comp.setEditable(True)
        self.comp.setInsertPolicy(QComboBox.NoInsert)
        self.comp.completer().setFilterMode(Qt.MatchContains)
        self.comp.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.stage_cb = QComboBox()
        g.addRow(_tr("Shooter"), self.comp)
        g.addRow(_tr("Stage"), self.stage_cb)
        lay.addWidget(box)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText(_tr("Use these results"))
        self.bb.accepted.connect(self.fetch_stage)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)
        self._set_ready(False)

    def _set_ready(self, ready: bool):
        self.comp.setEnabled(ready)
        self.stage_cb.setEnabled(ready)
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ready)

    def _busy(self, on: bool, msg: str = ""):
        self.b_fetch.setEnabled(not on)
        self.bb.setEnabled(not on)
        self.status.setText(msg)

    def _run(self, fn, done, what):
        """Run a network call in the background."""
        self._busy(True, what)
        job = _Job(fn, self)
        self._jobs.append(job)

        def failed(e):
            self._busy(False)
            if not isinstance(e, ssi_public.SSIError):
                applog.error("fetching results failed: %s", "".join(traceback.format_exception(e)))
            unreached = isinstance(e.__cause__, OSError) and not isinstance(e.__cause__, urllib.error.HTTPError)
            more = " " + _tr("Help ▸ Check the connection… shows what stops it.") if unreached else ""
            self.status.setText(f"<span style='color:#f88'>{html.escape(str(e))}</span>{more}")

        def ok(v):
            self._busy(False)
            done(v)
        job.ok.connect(ok)
        job.failed.connect(failed)
        job.start()

    # -------------------------------------------------------------------------------
    def fetch_match(self):
        url = self.url.text().strip()
        try:
            ssi_public.parse_match_url(url)
        except ssi_public.SSIError as e:
            self.status.setText(f"<span style='color:#f88'>{e}</span>")
            return

        def load():
            m = self.public_client.match(url)
            return m, self.public_client.stage_rows(m.stages[0])   # shooter list from stage 1
        self._run(load, self._got_public, _tr("Reading the public results…"))

    def _got_public(self, res):
        m, rows = res
        self.match = m
        url = self.url.text().strip()
        self.last.url = url
        self.last.save()
        self.match_lbl.setText(_tr("<b>{0}</b> · {1} stages · {2} shooters with public results",
                                   m.name or _tr('Match ') + m.id, len(m.stages), len(rows)))
        self.comp.clear()
        for r in sorted(rows, key=lambda r: (r.last_name.casefold(), r.first_name.casefold())):
            self.comp.addItem(r.label, (r.first_name, r.last_name))
        self.stage_cb.clear()
        for s in m.stages:
            self.stage_cb.addItem(_tr("Stage {0}", s.number) + (f" – {s.name}" if s.name else ""), s.id)
        pick = self.last.picked.get("public:" + url)
        for i in range(self.comp.count()):
            f, l_ = self.comp.itemData(i)
            if (pick and list(pick) == [f, l_]) or (not pick and (f.casefold(), l_.casefold()) == self.want_name):
                self.comp.setCurrentIndex(i)
                break
        self._set_ready(bool(rows))
        self.status.setText(_tr("Pick the shooter and the stage. (Public pages have time and points, not the hits.)"))

    def fetch_stage(self):
        i = self.comp.currentIndex()
        if i < 0 or self.comp.itemText(i) != self.comp.currentText():
            txt = self.comp.currentText().casefold()
            i = next((k for k in range(self.comp.count()) if txt and txt in self.comp.itemText(k).casefold()), -1)
        sid = self.stage_cb.currentData()
        if i < 0 or sid is None:
            self.status.setText(_tr("<span style='color:#f88'>Pick a shooter and a stage.</span>"))
            return
        first, last = self.comp.itemData(i)
        stage = next(s for s in self.match.stages if s.id == sid)

        def done(rows):
            row = ssi_public.PublicClient.find(rows, first, last)
            if row is None:
                self.status.setText(_tr("<span style='color:#f88'>No public result for {0} {1} on stage {2} "
                                        "(not shot yet, or disqualified).</span>",
                                        first, last, stage.number))
                return
            self.stage, self.public_row, self.public_rows = stage, row, rows
            self.last.picked["public:" + self.url.text().strip()] = [first, last]
            self.last.save()
            self.accept()
        self._run(lambda: self.public_client.stage_rows(stage), done, _tr("Reading stage {0}…", stage.number))
