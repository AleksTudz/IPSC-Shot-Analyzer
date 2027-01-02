"""Start-of-session dialog: mode, sport, video(s), shooter info, score, logos and sponsors."""
from __future__ import annotations

import copy

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from ..i18n import tr as _tr
from .. import applog, overlays, scoring, ssi_public
from ..media import is_file
from ..models import LAYOUT_GHOST, LAYOUT_PANELS, MODE_SBS, MODES, Project, Shooter, Track
from ..roster import Profile, Roster, discipline_key, profile_from_shooter
from ..theme import Asset

VIDEO_FILTER = _tr("Video (*.mp4 *.mov *.m4v *.avi *.mkv *.MP4 *.MOV);;All files (*)")
IMAGE_FILTER = _tr("Images (*.png *.jpg *.jpeg *.svg *.webp *.bmp)")


def _icon(a: Asset) -> QIcon:
    img = QImage.fromData(a.bytes())
    return QIcon(QPixmap.fromImage(img.scaled(60, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation))) \
        if not img.isNull() else QIcon()


class ShooterForm(QGroupBox):
    def __init__(self, title: str, track: Track, dlg: "SetupDialog", parent=None):
        super().__init__(title, parent)
        self.track, self.dlg = track, dlg
        self.profile: Profile | None = None
        sh = track.shooter
        lay = QFormLayout(self)

        # saved shooters
        row = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.setToolTip(_tr("Fills in name, club, division, class, power factor, logos and sponsors.\n"
                              "Hits and points are always per stage."))
        self.saved.activated.connect(self._pick_saved)
        self.del_saved = QPushButton(_tr("Delete"))
        self.del_saved.setToolTip(_tr("Remove the chosen shooter from the saved list"))
        self.del_saved.clicked.connect(self._delete_saved)
        row.addWidget(self.saved, 1)
        row.addWidget(self.del_saved)
        lay.addRow(_tr("Saved shooter"), row)
        ssi_btn = QPushButton(_tr("Fetch results from Shoot'n Score It…"))
        ssi_btn.setToolTip(_tr("Paste the match link, pick the shooter and stage: time, points and placing are "
                               "filled in for you."))
        ssi_btn.clicked.connect(self._fetch_ssi)
        lay.addRow(_tr("Match results"), ssi_btn)
        paste_btn = QPushButton(_tr("Paste scores from the stage page…"))
        paste_btn.setToolTip(_tr("Open the stage page in your own browser, copy the Scores table and paste it "
                             "in: A/C/D/M, no-shoots, procedurals, time and points are read from your copy.\n"
                             "The app never fetches that page itself - the site asks automated clients to "
                             "stay off it."))
        paste_btn.clicked.connect(self._paste_scores)
        lay.addRow("", paste_btn)
        self.ssi_note = QLabel("")
        self.ssi_note.setStyleSheet("color:#7c7")
        self.ssi_note.setWordWrap(True)
        self.ssi_note.setVisible(False)
        lay.addRow("", self.ssi_note)
        self.remember = QCheckBox(_tr("Remember this shooter for later stages (name, club, division, class, "
                                  "logos, sponsors)"))
        self.remember.setChecked(True)
        lay.addRow(self.remember)

        row = QHBoxLayout()
        self.video = QLineEdit(track.video_path)
        btn = QPushButton(_tr("Browse…"))
        btn.clicked.connect(self._browse)
        row.addWidget(self.video, 1)
        row.addWidget(btn)
        lay.addRow(_tr("Video file"), row)

        self.camera = QComboBox()
        from ..models import CAMERAS, camera_of
        for k_, lab in CAMERAS:
            self.camera.addItem(lab, k_)
        self.camera.setToolTip(_tr("What this shooter's camera is looking at. It decides what the detector and "
                               "the AI\nlook for: gun recoil and muzzle flash on a head-cam, movement across "
                               "the bay from above.\nSide by side can mix the two."))
        self.camera.setCurrentIndex(max(0, self.camera.findData(
            track.camera or camera_of(dlg.project, track))))
        lay.addRow(_tr("Camera"), self.camera)
        self.camera_label = lay.labelForField(self.camera)

        self.first = QLineEdit(sh.first_name)
        self.last = QLineEdit(sh.last_name)
        self.display = QLineEdit(sh.display_name or sh.auto_display_name())
        self.display.setPlaceholderText(_tr("Shown on screen, e.g. J. Andersson"))
        self._display_touched = bool(sh.display_name) and sh.display_name != sh.auto_display_name()
        self.display.textEdited.connect(lambda _: setattr(self, "_display_touched", True))
        self.first.textChanged.connect(self._auto_name)
        self.last.textChanged.connect(self._auto_name)
        lay.addRow(_tr("First name"), self.first)
        lay.addRow(_tr("Last name"), self.last)
        lay.addRow(_tr("Name on screen"), self.display)
        self.club = QLineEdit(sh.club)
        lay.addRow(_tr("Club"), self.club)
        self._used, self._kind_was, self._sport = {}, "", ""
        self.kind = QComboBox()                    # what the divisions below are for
        self.kind.setToolTip(_tr("The list of divisions only has those that belong to it."))
        self.kind.activated.connect(self._kind_chosen)
        lay.addRow(_tr("Discipline"), self.kind)
        self.kind_label = lay.labelForField(self.kind)
        self.disc = QComboBox()
        self.disc.setEditable(True)
        lay.addRow(_tr("Division"), self.disc)
        self.cls = QComboBox()
        self.cls.setEditable(True)
        lay.addRow(_tr("Classification"), self.cls)
        self.cat = QComboBox()
        self.cat.setEditable(True)
        self.cat.setToolTip(_tr("How the shooter is entered, rather than how well they shoot:\n"
                            "Lady, Junior, Senior, Super Senior. Results print it as L / J / S / SS."))
        lay.addRow(_tr("Category"), self.cat)

        # hit-factor scoring (IPSC / USPSA / SRA)
        self.hf_box = QWidget()
        g = QGridLayout(self.hf_box)
        g.setContentsMargins(0, 0, 0, 0)
        self.spins = {}
        for col, (lab, attr) in enumerate([(_tr("Alpha"), "alpha"), (_tr("Charlie"), "charlie"), (_tr("Delta"), "delta"),
                                           (_tr("Mike"), "mike"), (_tr("Of which steel"), "steel"), (_tr("No-shoot"), "no_shoot"), (_tr("Procedural"), "procedurals")]):
            g.addWidget(QLabel(lab), 0, col)
            sp = QSpinBox()
            sp.setRange(0, 999)
            sp.setValue(getattr(sh, attr))
            sp.valueChanged.connect(self._auto_points)
            g.addWidget(sp, 1, col)
            self.spins[attr] = sp
        self.pf = QComboBox()
        self.pf.addItems(["Minor", "Major"])
        self.pf.setCurrentText(sh.power_factor or "Minor")
        self.pf.currentIndexChanged.connect(self._auto_points)
        g.addWidget(QLabel(_tr("Power factor")), 2, 0, 1, 2)
        g.addWidget(self.pf, 2, 2, 1, 2)
        lay.addRow(_tr("Hits"), self.hf_box)
        prow = QHBoxLayout()
        self.score = QDoubleSpinBox()
        self.score.setRange(-999, 9999)
        self.score.setDecimals(1)
        self.score.setValue(sh.score)
        self.auto = QCheckBox(_tr("Calculate from hits"))
        self.auto.setChecked(sh.score == 0 or abs(sh.score - scoring.ipsc_points(sh)) < 1e-6)
        self.auto.toggled.connect(self._auto_points)
        prow.addWidget(self.score)
        prow.addWidget(self.auto)
        self.points_row = QWidget()
        self.points_row.setLayout(prow)
        lay.addRow(_tr("Points"), self.points_row)
        self.points_label = lay.labelForField(self.points_row)
        self.hf_label = lay.labelForField(self.hf_box)

        # IDPA
        self.idpa_box = QWidget()
        g = QGridLayout(self.idpa_box)
        g.setContentsMargins(0, 0, 0, 0)
        self.idpa = {}
        for col, (lab, attr) in enumerate([("−0", "idpa_down0"), ("−1", "idpa_down1"), ("−3", "idpa_down3"),
                                           (_tr("Miss"), "idpa_miss"), (_tr("PE"), "idpa_pe"), (_tr("HNT"), "idpa_hnt"),
                                           (_tr("FTDR"), "idpa_ftdr")]):
            g.addWidget(QLabel(lab), 0, col)
            sp = QSpinBox()
            sp.setRange(0, 999)
            sp.setValue(getattr(sh, attr))
            g.addWidget(sp, 1, col)
            self.idpa[attr] = sp
        lay.addRow(_tr("IDPA hits / penalties"), self.idpa_box)
        self.idpa_label = lay.labelForField(self.idpa_box)
        # result from the RO's shot timer: the app then only looks between the beep and that
        # time, and picks exactly this many shots (neighbouring bays can't add any)
        trow = QHBoxLayout()
        self.otime = QDoubleSpinBox()
        self.otime.setRange(0, 999.99)
        self.otime.setDecimals(2)
        self.otime.setSuffix(" s")
        self.otime.setSpecialValueText(_tr("not entered"))
        self.otime.setValue(sh.official_time)
        self.rounds = QSpinBox()
        self.rounds.setRange(0, 999)
        self.rounds.setSpecialValueText(_tr("not entered"))
        self.rounds.setValue(sh.rounds_fired)
        trow.addWidget(QLabel(_tr("Time")))
        trow.addWidget(self.otime)
        trow.addWidget(QLabel(_tr("Rounds fired")))
        trow.addWidget(self.rounds)
        trow.addStretch(1)
        tw = QWidget()
        tw.setLayout(trow)
        tw.setToolTip(_tr("From the RO's shot timer / score sheet. Strongly recommended at busy ranges:\n"
                      "bangs after the official time are ignored, and the app picks exactly\n"
                      "this many shots - so shots from neighbouring bays can't be counted."))
        lay.addRow(_tr("Shot timer"), tw)
        self.dq = QCheckBox(_tr("Disqualified (DQ)"))
        self.dq.setChecked(sh.dq)
        lay.addRow(self.dq)
        self.win = QCheckBox(_tr("Stage win"))
        self.win.setChecked(bool(getattr(sh, "stage_win", False)))
        self.win.setToolTip(_tr("Mark that this shooter won the stage. The result card gets range rings and a radar\n"
                            "sweep behind it, lock-on corner brackets, sight ticks and a STAGE WIN badge."))
        lay.addRow(self.win)

        # logos + sponsors
        self.logo_cb, self.club_logo_cb = QComboBox(), QComboBox()
        for cb, attr, lab in ((self.logo_cb, "logo_id", _tr("Own / team logo")), (self.club_logo_cb, "club_logo_id",
                                                                             _tr("Club logo"))):
            r = QHBoxLayout()
            r.addWidget(cb, 1)
            b = QPushButton(_tr("Upload…"))
            b.clicked.connect(lambda _, cb=cb: self._upload_into(cb))
            r.addWidget(b)
            lay.addRow(lab, r)
        self.sponsors = QListWidget()
        self.sponsors.setIconSize(QSize(60, 30))
        self.sponsors.setMaximumHeight(110)
        r = QVBoxLayout()
        r.addWidget(self.sponsors)
        b = QPushButton(_tr("Upload sponsor logos…"))
        b.clicked.connect(self._upload_sponsors)
        r.addWidget(b)
        lay.addRow(_tr("Sponsors"), r)
        self.refresh_assets()

    # -- saved shooters -----------------------------------------------------------
    def refresh_saved(self):
        key = self.profile.key if self.profile else Profile(first_name=self.first.text(),
                                                            last_name=self.last.text()).key
        self.saved.clear()
        self.saved.addItem(_tr("— choose a saved shooter —") if self.dlg.roster.profiles
                           else _tr("(no saved shooters yet – they're saved when you press OK)"), "")
        for p in self.dlg.roster.sorted():
            self.saved.addItem(p.label, p.key)
        self.saved.setCurrentIndex(max(0, self.saved.findData(key)))
        self.del_saved.setEnabled(self.saved.currentIndex() > 0)

    def _pick_saved(self, *_):
        prof = self.dlg.roster.find(self.saved.currentData() or "")
        self.del_saved.setEnabled(prof is not None)
        if prof:
            self.load_profile(prof)

    def load_profile(self, prof: Profile):
        """Fill the shooter's details from a saved profile. Hits/points are left alone."""
        self.profile = prof
        tmp = Shooter()
        self.dlg.roster.apply_to(prof, tmp, self.dlg.sport.currentText(), self.dlg.project.assets)
        for w, v in ((self.first, tmp.first_name), (self.last, tmp.last_name), (self.club, tmp.club)):
            w.blockSignals(True)
            w.setText(v)
            w.blockSignals(False)
        self.display.setText(tmp.display_name)
        self._display_touched = bool(prof.display_name)
        sport = self.dlg.sport.currentText()
        if sport in prof.divisions:
            self._set_division(sport, prof.divisions[sport])
        self.cls.setCurrentText(prof.classifications.get(sport, ""))
        self.pf.setCurrentText(tmp.power_factor)
        self.dlg.refresh_assets()
        self.logo_cb.setCurrentIndex(max(0, self.logo_cb.findData(tmp.logo_id)))
        self.club_logo_cb.setCurrentIndex(max(0, self.club_logo_cb.findData(tmp.club_logo_id)))
        for i in range(self.sponsors.count()):
            it = self.sponsors.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in tmp.sponsor_ids else Qt.Unchecked)
        self.saved.setCurrentIndex(max(0, self.saved.findData(prof.key)))
        self.del_saved.setEnabled(True)

    def _fetch_ssi(self):
        from .ssi_dialog import SSIImportDialog
        dlg = SSIImportDialog(self.first.text(), self.last.text(), self)
        if not dlg.exec():
            return
        if dlg.public_row is not None:
            self.apply_ssi_public(dlg.match, dlg.stage, dlg.public_row,
                                  getattr(dlg, "public_rows", []))

    def _paste_scores(self):
        from .paste_dialog import PasteScoresDialog
        dlg = PasteScoresDialog(self, self.first.text().strip(), self.last.text().strip())
        if dlg.exec() != QDialog.Accepted or dlg.row is None:
            return
        self.apply_pasted(dlg.row, dlg.min_shots())

    def apply_pasted(self, row, min_shots=None):
        """A row the user copied from the stage page: hits, time and points."""
        if not scoring.is_hit_factor(self.dlg.sport.currentText()):
            self.dlg.sport.setCurrentText("IPSC")
        for attr, val in (("alpha", row.a), ("charlie", row.c), ("delta", row.d), ("mike", row.miss),
                          ("no_shoot", row.no_shoot), ("procedurals", row.procedural)):
            sp = self.spins.get(attr)
            if sp is not None:
                sp.setValue(int(val))
        if row.time is not None:
            self.otime.setValue(row.time)
        if row.points is not None:
            self.auto.setChecked(False)
            self.score.setValue(row.points)
        if min_shots:
            self.dlg.min_shots.setValue(int(min_shots))
        extra = _tr(", stage minimum {0}", min_shots) if min_shots else ""
        self.ssi_note.setStyleSheet("color:#7c7")
        self.ssi_note.setText(_tr("✓ Pasted from the stage page: {0}A {1}C {2}D {3}M {4}NS {5}P", row.a, row.c,
                                  row.d, row.miss, row.no_shoot, row.procedural)
                              + (f", {row.time:.2f} s" if row.time is not None else "")
                              + (_tr(", {0} pts", row.points) if row.points is not None else "")
                              + _tr("{0}. Enter rounds fired yourself.", extra))
        self.ssi_note.setVisible(True)

    def apply_ssi_public(self, match, stage, row, rows=()):
        """Public results: time, points, division, club, power factor, and where they came.

        Hits stay as they are - see ssi_public's module docstring for why this route cannot
        have them.
        """
        if not scoring.is_hit_factor(self.dlg.sport.currentText()):
            self.dlg.sport.setCurrentText("IPSC")
        for w, v in ((self.first, row.first_name), (self.last, row.last_name)):
            w.blockSignals(True)
            w.setText(v)
            w.blockSignals(False)
        if not self._display_touched:
            self._auto_name()
        if row.division:
            sport = self.dlg.sport.currentText()
            self._set_division(sport, scoring.from_results(sport, row.division, [r.division for r in rows or ()],
                                                           self.kind.currentData() or ""))
        if row.power_factor:
            self.pf.setCurrentText(row.power_factor)
        if row.points is not None:
            self.auto.setChecked(False)
            self.score.setValue(row.points)
        if row.time is not None:
            self.otime.setValue(row.time)
        # the match and the stage, for the overlay
        if match is not None and getattr(match, "name", "") and not self.dlg.match_name.text().strip():
            self.dlg.match_name.setText(match.name)
        if not self.dlg.stage_no.text().strip():
            self.dlg.stage_no.setText(str(stage.number))
        if not self.dlg.stage.text().strip():
            self.dlg.stage.setText(stage.name or _tr("Stage {0}", stage.number))
        # where they came on the stage, which only this route can know
        if rows:
            try:
                d, d_of, c, c_of = ssi_public.placings(list(rows), row)
                self._placings = (d, d_of, c, c_of)
                self._best_hf = ssi_public.best_hit_factor(list(rows), row)
                self._field_hf = ssi_public.field_hit_factors(list(rows), row)
            except Exception:
                applog.quiet("the placing in the division couldn't be worked out")
                self._placings = None
        hf = _tr(" · HF {0:.4f}", row.hit_factor) if row.hit_factor else ""
        self.ssi_note.setText(_tr("✓ Public results from Shoot'n Score It: stage {0} – {1:g} pts, {2:.2f} "
                                  "s{3}. The hits aren't on those pages: use “Paste scores from the stage page…”, or "
                                  "type them in below. Enter rounds fired yourself.",
                                  stage.number, row.points or 0, row.time or 0, hf))
        self.ssi_note.setVisible(True)

    def _delete_saved(self):
        prof = self.dlg.roster.find(self.saved.currentData() or "")
        if not prof:
            return
        if QMessageBox.question(self, _tr("Delete saved shooter"),
                                _tr("Remove {0} from the saved shooters?\nThis stage keeps the details that "
                                    "are filled in now.", prof.label)) != QMessageBox.Yes:
            return
        self.dlg.roster.remove(prof.key)
        self.dlg.save_roster()
        self.profile = None
        self.remember.setChecked(False)
        self.dlg.refresh_saved()

    # -- sport-dependent fields --------------------------------------------------
    def _set_division(self, sport: str, division: str):
        """Fill in a division, with the discipline and the list that it belongs to."""
        kinds = scoring.DISCIPLINES.get(sport, {})
        if sport != self._sport:
            self._sport = sport
            self.kind.clear()
            for name in kinds:
                self.kind.addItem(_tr(scoring.DISCIPLINE_LABELS[name]) if name in scoring.DISCIPLINE_LABELS else name, name)
            # DMR is one discipline, and its rulebook sorts the divisions by calibre and kind
            self.kind_label.setText(_tr("Division group") if sport == "DMR" else _tr("Discipline"))
        name = scoring.discipline_of(sport, division)
        if name:
            self.kind.setCurrentIndex(self.kind.findData(name))
        self._kind_was = self.kind.currentData() or ""
        self.disc.clear()
        self.disc.addItems(kinds[self._kind_was][1] if kinds else [])
        self.disc.setCurrentText(division)

    def _kind_chosen(self, *_):
        """Another discipline: the division last used in it, else the one of the same kind, else the first."""
        sport, new, was = self._sport, self.kind.currentData(), self.disc.currentText()
        if new == self._kind_was:
            return
        self._used[discipline_key(sport, self._kind_was)] = was
        saved = self.profile.by_discipline if self.profile else {}
        key = discipline_key(sport, new)
        self._set_division(sport, self._used.get(key) or saved.get(key) or scoring.same_in(sport, new, was)
                           or scoring.DISCIPLINES[sport][new][1][0])

    def set_sport(self, sport: str):
        sh = self.track.shooter
        cur = self.disc.currentText() or sh.discipline
        was = self._sport
        if was and was != sport:                   # a division of the other sport has nothing to do in this one
            self._used[was] = cur
            if sport in self._used:
                cur = self._used[sport]
            elif cur in scoring.DIVISIONS[was] and cur not in scoring.DIVISIONS[sport]:
                cur = scoring.DIVISIONS[sport][0]
        if self.profile and sport in self.profile.divisions:
            cur = self.profile.divisions[sport]
        self._set_division(sport, cur)
        cur = self.cls.currentText() or sh.classification
        if self.profile and sport in self.profile.classifications:
            cur = self.profile.classifications[sport]
        self.cls.clear()
        self.cls.addItems(scoring.CLASSES.get(sport, [""]))
        keep = self.cat.currentText() or getattr(sh, "category", "")
        self.cat.clear()
        self.cat.addItems(scoring.CATEGORIES.get(sport, [""]))
        self.cat.setCurrentText(keep)
        self.cls.setCurrentText(cur)
        hf = scoring.is_hit_factor(sport)
        for w in (self.hf_box, self.points_row, self.points_label, self.hf_label):
            w.setVisible(hf)
        for w in (self.idpa_box, self.idpa_label):
            w.setVisible(not hf)

    def _auto_points(self, *_):
        self.score.setEnabled(not self.auto.isChecked())
        if self.auto.isChecked():
            tmp = Shooter(**{k: s.value() for k, s in self.spins.items()}, power_factor=self.pf.currentText())
            self.score.setValue(scoring.ipsc_points(tmp))

    # -- assets -------------------------------------------------------------------
    def refresh_assets(self):
        sh = self.track.shooter
        assets = self.dlg.project.assets
        for cb, cur in ((self.logo_cb, self.logo_cb.currentData() if self.logo_cb.count() else sh.logo_id),
                        (self.club_logo_cb, self.club_logo_cb.currentData() if self.club_logo_cb.count()
                         else sh.club_logo_id)):
            cb.clear()
            cb.addItem(_tr("(none)"), "")
            for a in assets.values():
                cb.addItem(_icon(a), a.name, a.id)
            cb.setCurrentIndex(max(0, cb.findData(cur)))
        checked = {self.sponsors.item(i).data(Qt.UserRole) for i in range(self.sponsors.count())
                   if self.sponsors.item(i).checkState() == Qt.Checked} if self.sponsors.count() else set(sh.sponsor_ids)
        self.sponsors.clear()
        for a in assets.values():
            it = QListWidgetItem(_icon(a), a.name)
            it.setData(Qt.UserRole, a.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if a.id in checked else Qt.Unchecked)
            self.sponsors.addItem(it)

    def _add_files(self, files):
        ids = []
        for f in files:
            a = Asset.from_file(f)
            if QImage.fromData(a.bytes()).isNull():
                QMessageBox.warning(self, _tr("Image"), _tr("Couldn't read {0} as an image.", f))
                continue
            self.dlg.project.assets[a.id] = a
            ids.append(a.id)
        self.dlg.refresh_assets()
        return ids

    def _upload_into(self, cb):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Choose logo"), "", IMAGE_FILTER)
        if f:
            ids = self._add_files([f])
            if ids:
                cb.setCurrentIndex(cb.findData(ids[0]))

    def _upload_sponsors(self):
        files, _ = QFileDialog.getOpenFileNames(self, _tr("Choose sponsor logos"), "", IMAGE_FILTER)
        ids = self._add_files(files)
        for i in range(self.sponsors.count()):
            if self.sponsors.item(i).data(Qt.UserRole) in ids:
                self.sponsors.item(i).setCheckState(Qt.Checked)

    # -- misc ----------------------------------------------------------------------
    def _auto_name(self):
        if not self._display_touched:
            s = Shooter(first_name=self.first.text(), last_name=self.last.text())
            self.display.setText(s.auto_display_name())

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Choose video"), "", VIDEO_FILTER)
        if f:
            self.video.setText(f)

    def set_camera_choice(self, choosable: bool, fixed: str):
        """Side by side lets each shooter have their own kind of camera; the other modes don't."""
        self.camera.setVisible(choosable)
        if self.camera_label is not None:
            self.camera_label.setVisible(choosable)
        if not choosable:
            self.camera.setCurrentIndex(max(0, self.camera.findData(fixed)))

    def apply(self):
        t = self.track
        self.spins["steel"].setValue(min(self.spins["steel"].value(), self.spins["alpha"].value()))
        t.camera = self.camera.currentData()
        new_path = self.video.text().strip()
        if new_path != t.video_path:
            t.video_path = new_path
            t.beep_time, t.shots, t.shot_conf, t.stop_time, t.rejected = None, [], [], None, []
            t.clear_trace()
            t.rejected_why = []
            t.shot_marks, t.pauses, t.what_ifs, t.guns, t.log_id = [], [], [], [], ""       # another film, another run
            t.target_kinds, t.shooter.steel = [], 0
            t.place_by_hand, t.place_starts, t.place_needs = False, [], []
            t.shooter.gun_hits = {}
        sh = t.shooter
        sh.first_name, sh.last_name = self.first.text().strip(), self.last.text().strip()
        sh.display_name = self.display.text().strip()
        sh.club, sh.discipline = self.club.text().strip(), self.disc.currentText().strip()
        sh.classification = self.cls.currentText().strip()
        sh.category = self.cat.currentText().strip()
        for attr, sp in list(self.spins.items()) + list(self.idpa.items()):
            setattr(sh, attr, sp.value())
        sh.power_factor = self.pf.currentText()
        self._auto_points()
        sh.score = self.score.value()
        sh.dq = self.dq.isChecked()
        sh.stage_win = self.win.isChecked()
        # Only ever set from a fetch: there is nowhere else a placing could come from, so a
        # stage entered by hand simply has no placing box.
        got = getattr(self, "_placings", None)
        if got:
            sh.stage_place, sh.stage_place_of, sh.combined_place, sh.combined_place_of = got
            sh.stage_best_hf = float(getattr(self, "_best_hf", 0.0) or 0.0)
            sh.stage_field = list(getattr(self, "_field_hf", []))
        sh.official_time = self.otime.value()
        sh.rounds_fired = self.rounds.value()
        sh.logo_id = self.logo_cb.currentData() or ""
        sh.club_logo_id = self.club_logo_cb.currentData() or ""
        sh.sponsor_ids = [self.sponsors.item(i).data(Qt.UserRole) for i in range(self.sponsors.count())
                          if self.sponsors.item(i).checkState() == Qt.Checked]


class SetupDialog(QDialog):
    def __init__(self, project: Project | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Stage setup"))
        self.setMinimumWidth(700)
        self.roster = Roster()
        new = project is None
        self.project = copy.deepcopy(project) if project else Project()
        from .. import settings as app_settings
        self.new = bool(new)
        like_last = app_settings.get().start_like_last
        if new:   # new stages: export defaults and default overlay from Settings
            st = app_settings.get()
            st.apply_export_defaults(self.project.export)
            if st.default_theme:
                from .settings_dialog import load_theme_file
                load_theme_file(st.default_theme, self.project)
        if new and like_last:   # a new stage starts with the last stage's type, sport and layout
            ls = self.roster.last_setup
            if ls.get("mode") in MODES:
                self.project.mode = ls["mode"]
            if ls.get("sport") in scoring.SPORTS:
                self.project.sport = ls["sport"]
            if ls.get("layout") in (LAYOUT_PANELS, LAYOUT_GHOST):
                self.project.layout = ls["layout"]
        while len(self.project.tracks) < 2:
            self.project.tracks.append(Track())
        outer = QVBoxLayout(self)
        body = QWidget()
        lay = QVBoxLayout(body)

        top = QFormLayout()
        self.mode = QComboBox()
        for k, v in MODES.items():
            self.mode.addItem(v, k)
        self.mode.setCurrentIndex(list(MODES).index(self.project.mode))
        top.addRow(_tr("Video type"), self.mode)
        self.sport = QComboBox()
        self.sport.addItems(scoring.SPORTS)
        self.sport.setCurrentText(self.project.sport)
        top.addRow(_tr("Sport / rules"), self.sport)
        self.layout_box = QComboBox()
        self.layout_box.addItem(_tr("Two panels next to each other"), LAYOUT_PANELS)
        self.layout_box.addItem(_tr("Ghost overlay – shooter 2 laid over shooter 1 (same camera position)"), LAYOUT_GHOST)
        self.layout_box.setCurrentIndex(0 if self.project.layout == LAYOUT_PANELS else 1)
        top.addRow(_tr("Side-by-side layout"), self.layout_box)
        self.match_name = QLineEdit(getattr(self.project, "match_name", ""))
        self.match_name.setPlaceholderText(_tr("e.g. Smedjans X-mas 2026"))
        self.match_name.setToolTip(_tr("Shown on the overlay. Filled in for you when a match is "
                                   "fetched from Shoot'n Score It."))
        top.addRow(_tr("Match name"), self.match_name)
        stage_row = QHBoxLayout()
        self.stage_no = QLineEdit(str(getattr(self.project, "stage_no", "") or ""))
        self.stage_no.setPlaceholderText("3")
        self.stage_no.setMaximumWidth(70)
        self.stage_no.setToolTip(_tr("The stage's number as printed - \"3\", \"3A\" and \"12\" all work."))
        self.stage = QLineEdit(self.project.stage_name)
        self.stage.setPlaceholderText(_tr("e.g. Stage 4 – Swedish Open"))
        stage_row.addWidget(self.stage_no)
        stage_row.addWidget(self.stage, 1)
        sw = QWidget()
        sw.setLayout(stage_row)
        top.addRow(_tr("Stage number and name"), sw)
        self.min_shots = QSpinBox()
        self.min_shots.setRange(0, 999)
        self.min_shots.setMaximumWidth(80)
        self.min_shots.setSpecialValueText(_tr("not set"))
        self.min_shots.setValue(int(getattr(self.project, "min_shots", 0) or 0))
        self.min_shots.setToolTip(_tr("Rounds this stage requires as a minimum.\n"
                                  "The result screen then shows it beside the shots fired, so a run that "
                                  "needed make-ups is obvious."))
        top.addRow(_tr("Minimum shots (stage)"), self.min_shots)
        dmr_row = QHBoxLayout()
        self.dmr_limit = QDoubleSpinBox()
        self.dmr_limit.setRange(0.0, 999.0)
        self.dmr_limit.setDecimals(1)
        self.dmr_limit.setSuffix(" s")
        self.dmr_limit.setSpecialValueText(_tr("no limit"))
        self.dmr_limit.setValue(float(getattr(self.project, "dmr_time_limit", 0.0) or 0.0))
        self.dmr_limit.setToolTip(_tr("DMR: the stage's par time. Seconds left on the clock earn par-time "
                                  "points, but only on a clean stage."))
        self.dmr_factor = QDoubleSpinBox()
        self.dmr_factor.setRange(0.01, 2.0)
        self.dmr_factor.setDecimals(2)
        self.dmr_factor.setSingleStep(0.05)
        self.dmr_factor.setValue(float(getattr(self.project, "dmr_time_factor", 1.0) or 1.0))
        self.dmr_factor.setToolTip(_tr("DMR: par-time points per second remaining, 0.01 to 2.00, awarded in\n"
                                   "tenths. A 20 s par at 0.05 gives 0.2 for finishing in 15.15 s.\n"
                                   "The rulebook suggests keeping them under about a fifth of a stage's "
                                   "score."))
        dmr_row.addWidget(QLabel(_tr("Par time")))
        dmr_row.addWidget(self.dmr_limit)
        dmr_row.addWidget(QLabel(_tr("Factor")))
        dmr_row.addWidget(self.dmr_factor)
        dmr_row.addStretch(1)
        self.dmr_row_w = QWidget()
        self.dmr_row_w.setLayout(dmr_row)
        self.dmr_label = QLabel(_tr("DMR par time"))
        top.addRow(self.dmr_label, self.dmr_row_w)
        lay.addLayout(top)

        self.f1 = ShooterForm(_tr("Shooter 1"), self.project.tracks[0], self)
        self.f2 = ShooterForm(_tr("Shooter 2"), self.project.tracks[1], self)
        lay.addWidget(self.f1)
        lay.addWidget(self.f2)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(body)
        outer.addWidget(sc, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.sport.currentTextChanged.connect(self._sport_changed)
        self._sport_changed(self.project.sport)
        self._mode_changed()
        self.refresh_saved()
        if new and like_last:   # ...and with the same shooters, ready for this stage's hits
            for form, key in zip((self.f1, self.f2), self.roster.last):
                prof = self.roster.find(key)
                if prof:
                    form.load_profile(prof)
        self.resize(760, 900)

    def refresh_saved(self):
        self.f1.refresh_saved()
        self.f2.refresh_saved()

    def save_roster(self) -> bool:
        try:
            self.roster.save()
            return True
        except OSError as e:
            QMessageBox.warning(self, _tr("Saved shooters"), _tr("Couldn't save the shooter list:\n{0}", e))
            return False

    def refresh_assets(self):
        self.f1.refresh_assets()
        self.f2.refresh_assets()

    def _sport_changed(self, sport):
        self.f1.set_sport(sport)
        self.f2.set_sport(sport)
        dmr = scoring.is_points(sport)          # the time factor only means anything in DMR
        self.dmr_row_w.setVisible(dmr)
        self.dmr_label.setVisible(dmr)

    def _mode_changed(self):
        mode = self.mode.currentData()
        sbs = mode == MODE_SBS
        self.f2.setVisible(sbs)
        self.layout_box.setEnabled(sbs)
        # only side by side can mix the two kinds of footage; otherwise the stage type says it
        from ..models import CAMERA_HUD, CAMERA_TOPDOWN, MODE_HUD
        for form in (self.f1, self.f2):
            form.set_camera_choice(sbs, CAMERA_HUD if mode == MODE_HUD else CAMERA_TOPDOWN)

    def _ok(self):
        pr = self.project
        pr.mode = self.mode.currentData()
        pr.sport = self.sport.currentText()
        pr.layout = self.layout_box.currentData()
        pr.match_name = self.match_name.text().strip()
        pr.stage_no = self.stage_no.text().strip()
        pr.stage_name = self.stage.text().strip()
        pr.min_shots = int(self.min_shots.value())
        pr.dmr_time_limit = float(self.dmr_limit.value())
        pr.dmr_time_factor = float(self.dmr_factor.value())
        self.f1.apply()
        self.f2.apply()
        n = 2 if pr.mode == MODE_SBS else 1
        for i in range(n):
            if not is_file(pr.tracks[i].video_path):
                QMessageBox.warning(self, _tr("Video missing"), _tr("Choose a video file for shooter {0}.", i + 1))
                return
        if pr.mode != MODE_SBS:
            pr.tracks = pr.tracks[:1] + [t for t in pr.tracks[1:] if t.video_path]
        # remember the shooters (details only - never this stage's hits) and this stage's setup
        keys = []
        for form in (self.f1, self.f2)[:n]:
            sh = form.track.shooter
            if form.remember.isChecked():
                prof = self.roster.upsert(profile_from_shooter(sh, pr.sport), pr.assets)
                if prof:
                    keys.append(prof.key)
            else:
                keys.append(Profile(first_name=sh.first_name, last_name=sh.last_name).key)
        self.roster.last = keys
        self.roster.last_setup = {"mode": pr.mode, "sport": pr.sport, "layout": pr.layout}
        self.save_roster()
        overlays.adopt(pr, self.new)
        self.accept()
