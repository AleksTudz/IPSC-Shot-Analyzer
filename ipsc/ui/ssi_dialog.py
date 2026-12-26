"""'Fetch from Shoot'n Score It' – paste a match link, pick shooter and stage, get the results."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton,
                               QVBoxLayout)

from ..i18n import tr as _tr
from .. import ssi, ssi_public
from ..learn import data_dir

SETTINGS_FILE = "shootnscoreit.json"


def credentials() -> ssi.Credentials:
    return ssi.Credentials(data_dir() / SETTINGS_FILE)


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
    """After exec(): .match, .stage, .competitor, .card hold the chosen result."""

    def __init__(self, first_name: str = "", last_name: str = "", parent=None, client: Optional[ssi.SSIClient] = None,
                 public: Optional[ssi_public.PublicClient] = None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Fetch results from Shoot'n Score It"))
        self.setMinimumWidth(640)
        self.creds = client.creds if client else credentials()
        self.client = client or ssi.SSIClient(self.creds)
        self.want_name = (first_name.strip().casefold(), last_name.strip().casefold())
        self.match: Optional[ssi.Match] = None
        self.stage = self.competitor = self.card = None
        self.public_client = public or ssi_public.PublicClient()
        self.public_row: Optional[ssi_public.PublicRow] = None
        self.public_rows: list = []          # everyone on the stage, for working out placings
        self._jobs = []

        lay = QVBoxLayout(self)
        self.m_public = QRadioButton(_tr("Public results – no account needed (time, points, hit factor; no A/C/D)"))
        self.m_account = QRadioButton(_tr("My SSI account – also the hits A / C / D / M, no-shoots, procedurals "
                                      "(needs your API key)"))
        (self.m_account if self.creds.api_key else self.m_public).setChecked(True)
        self.m_public.toggled.connect(self._mode_changed)
        lay.addWidget(self.m_public)
        lay.addWidget(self.m_account)
        acc = QGroupBox(_tr("Your Shoot'n Score It account"))
        self.acc_box = acc
        f = QFormLayout(acc)
        self.api_key = QLineEdit(self.creds.api_key)
        self.api_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.api_key.setPlaceholderText(_tr("From Account settings on shootnscoreit.com"))
        self.email = QLineEdit(self.creds.email)
        self.email.setPlaceholderText("you@example.com")
        f.addRow(_tr("API key"), self.api_key)
        f.addRow(_tr("Email"), self.email)
        self.login_state = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.login_state, 1)
        self.b_logout = QPushButton(_tr("Log out"))
        self.b_logout.clicked.connect(self._logout)
        row.addWidget(self.b_logout)
        f.addRow("", row)
        note = QLabel(_tr("Your password is only used to log in and is never saved. ") + (
            _tr("The API key and the login are kept in this computer's keyring, so you don't have to log in again.")
            if ssi.Credentials.remembers() else
            _tr("This computer has no keyring to keep them safe in, so the API key and the login are forgotten "
            "when the app closes.")))
        note.setWordWrap(True)
        note.setStyleSheet("color:#9ab")
        f.addRow(note)
        lay.addWidget(acc)

        box = QGroupBox(_tr("Match"))
        g = QFormLayout(box)
        r = QHBoxLayout()
        self.url = QLineEdit(self.creds.last_match_url)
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
        self._update_login_state()
        self._mode_changed()

    @property
    def public(self) -> bool:
        return self.m_public.isChecked()

    def _mode_changed(self, *_):
        self.acc_box.setVisible(not self.public)
        self.match = None
        self.comp.clear()
        self.stage_cb.clear()
        self.match_lbl.setText("")
        self._set_ready(False)
        self.adjustSize()

    # -------------------------------------------------------------------------------
    def _update_login_state(self):
        logged = bool(self.client.jwt or self.creds.refresh_token)
        self.login_state.setText(_tr("✓ Logged in") if logged else _tr("Not logged in – you'll be asked for your password once."))
        self.b_logout.setVisible(logged)

    def _logout(self):
        self.client.jwt = ""
        self.creds.forget_login()
        self._update_login_state()

    def _save_account(self):
        new_key, new_mail = self.api_key.text().strip(), self.email.text().strip()
        if new_mail != self.creds.email:
            self.client.jwt = ""
            self.creds.refresh_token = ""
        self.creds.api_key, self.creds.email = new_key, new_mail
        self.creds.save()

    def _set_ready(self, ready: bool):
        self.comp.setEnabled(ready)
        self.stage_cb.setEnabled(ready)
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ready)

    def _busy(self, on: bool, msg: str = ""):
        self.b_fetch.setEnabled(not on)
        self.bb.setEnabled(not on)
        self.status.setText(msg)

    def _run(self, fn, done, what):
        """Run a network call in the background; ask for the password if a login is needed."""
        self._busy(True, what)
        job = _Job(fn, self)
        self._jobs.append(job)

        def failed(e):
            self._busy(False)
            if isinstance(e, ssi.SSILoginNeeded):
                if self._ask_login():
                    self._run(fn, done, what)
                return
            self.status.setText(f"<span style='color:#f88'>{e}</span>")

        def ok(v):
            self._busy(False)
            self._update_login_state()
            done(v)
        job.ok.connect(ok)
        job.failed.connect(failed)
        job.start()

    def _ask_login(self) -> bool:
        if not self.creds.email:
            QMessageBox.information(self, _tr("Shoot'n Score It"), _tr("Enter your API key and the email of your SSI account."))
            return False
        pwd, ok = QInputDialog.getText(self, _tr("Log in to Shoot'n Score It"),
                                       _tr("Password for {0}\n(used once to log in – never saved):",
                                           self.creds.email),
                                       QLineEdit.Password)
        if not ok or not pwd:
            return False
        try:
            self.client.login(pwd)
        except ssi.SSIError as e:
            self.status.setText(f"<span style='color:#f88'>{e}</span>")
            return False
        finally:
            pwd = ""  # noqa: F841 – drop our reference straight away
        self._update_login_state()
        return True

    # -------------------------------------------------------------------------------
    def fetch_match(self):
        url = self.url.text().strip()
        try:
            ssi.parse_match_url(url)
        except ssi.SSIError as e:
            self.status.setText(f"<span style='color:#f88'>{e}</span>")
            return
        if self.public:
            def load():
                m = self.public_client.match(url)
                return m, self.public_client.stage_rows(m.stages[0])   # shooter list from stage 1
            self._run(load, self._got_public, _tr("Reading the public results…"))
            return
        self._save_account()
        if not self.creds.configured:
            self.status.setText(_tr("<span style='color:#f88'>Enter your API key and email first.</span>"))
            return
        self._run(lambda: self.client.match(url), self._got_match, _tr("Fetching the match…"))

    def _got_match(self, m: ssi.Match):
        self.match = m
        url = self.url.text().strip()
        self.creds.last_match_url = url
        self.creds.save()
        self.match_lbl.setText(f"<b>{m.name}</b>" + (f" · {m.starts[:10]}" if m.starts else "")
                               + _tr(" · {0} stages · {1} shooters", len(m.stages), len(m.competitors)))
        self.comp.clear()
        for c in m.competitors:
            self.comp.addItem(c.label, c.id)
        self.stage_cb.clear()
        for s in m.stages:
            self.stage_cb.addItem(_tr("Stage {0}", s.number) + (f" – {s.name}" if s.name else ""), s.id)
        # preselect: the shooter picked last time for this match, else the one named in the form
        pick = self.creds.last_competitor.get(url)
        if pick is None and any(self.want_name):
            for c in m.competitors:
                if (c.first_name.casefold(), c.last_name.casefold()) == self.want_name:
                    pick = c.id
                    break
        if pick is not None and self.comp.findData(pick) >= 0:
            self.comp.setCurrentIndex(self.comp.findData(pick))
        self._set_ready(bool(m.competitors and m.stages))
        self.status.setText(_tr("Pick the shooter and the stage.") if m.competitors else
                            _tr("<span style='color:#f88'>No shooters with results in this match yet.</span>"))

    def _got_public(self, res):
        m, rows = res
        self.match = m
        url = self.url.text().strip()
        self.creds.last_match_url = url
        self.creds.save()
        self.match_lbl.setText(_tr("<b>{0}</b> · {1} stages · {2} shooters with public results",
                                   m.name or _tr('Match ') + m.id, len(m.stages), len(rows)))
        self.comp.clear()
        for r in sorted(rows, key=lambda r: (r.last_name.casefold(), r.first_name.casefold())):
            self.comp.addItem(r.label, (r.first_name, r.last_name))
        self.stage_cb.clear()
        for s in m.stages:
            self.stage_cb.addItem(_tr("Stage {0}", s.number) + (f" – {s.name}" if s.name else ""), s.id)
        pick = self.creds.last_competitor.get("public:" + url)
        for i in range(self.comp.count()):
            f, l_ = self.comp.itemData(i)
            if (pick and list(pick) == [f, l_]) or (not pick and (f.casefold(), l_.casefold()) == self.want_name):
                self.comp.setCurrentIndex(i)
                break
        self._set_ready(bool(rows))
        self.status.setText(_tr("Pick the shooter and the stage. (Public pages have time and points, not the hits.)"))

    def _fetch_public_stage(self):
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
            self.creds.last_competitor["public:" + self.url.text().strip()] = [first, last]
            self.creds.save()
            self.accept()
        self._run(lambda: self.public_client.stage_rows(stage), done, _tr("Reading stage {0}…", stage.number))

    def _chosen_competitor(self) -> Optional[ssi.Competitor]:
        cid = self.comp.currentData()
        if cid is None:                         # typed text: match it against the list
            txt = self.comp.currentText().casefold()
            for i in range(self.comp.count()):
                if txt and txt in self.comp.itemText(i).casefold():
                    cid = self.comp.itemData(i)
                    break
        return next((c for c in (self.match.competitors if self.match else []) if c.id == cid), None)

    def fetch_stage(self):
        if self.public:
            return self._fetch_public_stage()
        comp = self._chosen_competitor()
        sid = self.stage_cb.currentData()
        if comp is None or sid is None:
            self.status.setText(_tr("<span style='color:#f88'>Pick a shooter and a stage.</span>"))
            return
        stage = next(s for s in self.match.stages if s.id == sid)

        def done(cards):
            card = cards.get(comp.id)
            if card is None:
                self.status.setText(_tr("<span style='color:#f88'>No result for {0} {1} on stage {2} "
                                        "yet.</span>", comp.first_name,
                                        comp.last_name, stage.number))
                return
            self.stage, self.competitor, self.card = stage, comp, card
            self.creds.last_competitor[self.url.text().strip()] = comp.id
            self.creds.save()
            self.accept()
        self._run(lambda: self.client.scorecards(stage.id), done, _tr("Fetching stage {0}…", stage.number))
