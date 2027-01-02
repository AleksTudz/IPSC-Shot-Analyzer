"""Hits, penalties and time for the shooter being edited, always on the panel.

The same values are in *Edit ▸ Shooter info & score*, but scoring usually gets corrected while the
shots are being checked, so it belongs next to them rather than behind a dialog.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QSpinBox, QVBoxLayout, QWidget)

from ..i18n import tr as _tr
from .. import scoring

HF_FIELDS = [("A", "alpha", _tr("Alpha – 5 points")), ("C", "charlie", _tr("Charlie – 4 (Major) or 3 (Minor)")),
             ("D", "delta", _tr("Delta – 2 (Major) or 1 (Minor)")), ("M", "mike", _tr("Miss – minus 10")),
             (_tr("Steel"), "steel", _tr("How many of the alphas were on steel: poppers and plates.\nThey are counted as alphas in the results, so the "
                                         "points don't change.")),
             (_tr("NS"), "no_shoot", _tr("No-shoot hit – minus 10")),
             (_tr("Proc"), "procedurals", _tr("Procedural penalty – minus 10 each"))]

IDPA_FIELDS = [("−0", "idpa_down0", _tr("Down zero")), ("−1", "idpa_down1", _tr("Down one – 1 second")),
               ("−3", "idpa_down3", _tr("Down three – 3 seconds")), (_tr("Miss"), "idpa_miss", _tr("Miss – 5 seconds")),
               (_tr("PE"), "idpa_pe", _tr("Procedural error – 3 seconds")),
               (_tr("HNT"), "idpa_hnt", _tr("Hit on non-threat – 5 seconds")),
               (_tr("FTDR"), "idpa_ftdr", _tr("Failure to do right – 20 seconds"))]
DMR_FIELDS = [(_tr("Hits"), "dmr_hits", _tr("Hits on scoring targets – one point each")),
              (_tr("Deduct"), "dmr_deductions", _tr("The Deductions column in DMR results, taken off the points")),
              (_tr("No-shoot"), "dmr_no_shoots", _tr("Impacts on a no-shoot – minus one point each")),
              (_tr("Excess"), "dmr_excess", _tr("Rounds fired over the stage limit – minus one point each,\n"
                                       "and the time factor is forfeited"))]


def _grid(fields, spins, on_change) -> QWidget:
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(4)
    g.setVerticalSpacing(1)
    for col, (lab, attr, tip) in enumerate(fields):
        l = QLabel(lab)
        l.setToolTip(tip)
        l.setStyleSheet("color:#9ab")
        sp = QSpinBox()
        sp.setRange(0, 999)
        sp.setMaximumWidth(56)
        sp.setToolTip(tip)
        sp.setButtonSymbols(QSpinBox.NoButtons)
        sp.setAlignment(l.alignment())
        sp.valueChanged.connect(on_change)
        spins[attr] = sp
        g.addWidget(l, 0, col)
        g.addWidget(sp, 1, col)
    return w


class ScorePanel(QGroupBox):
    changed = Signal()
    editAll = Signal()

    def __init__(self, parent=None):
        super().__init__(_tr("Score"), parent)
        self.project = None
        self._loading = True
        self.track = None
        self.tracks = []
        self.index = 0
        self.sport = "IPSC"
        self.spins = {}
        v = QVBoxLayout(self)
        v.setSpacing(5)

        top = QHBoxLayout()
        self.who = QLabel("–")
        self.who.setStyleSheet("color:#d8dbe2; font-weight:bold")
        self.who_box = QComboBox()        # shown instead, when the stage has two shooters
        self.who_box.currentIndexChanged.connect(self._who_changed)
        top.addWidget(self.who_box)
        link = QLabel(_tr("<a href='x' style='color:#c9a96e'>All details…</a>"))
        link.setToolTip(_tr("Name, club, division, class, logos (Ctrl+I)"))
        link.linkActivated.connect(lambda _: self.editAll.emit())
        top.addWidget(self.who, 1)
        top.addWidget(link)
        v.addLayout(top)

        self.hf_box = _grid(HF_FIELDS, self.spins, self._changed)
        self.idpa_box = _grid(IDPA_FIELDS, self.spins, self._changed)
        self.dmr_box = QWidget()
        dg = QHBoxLayout(self.dmr_box)
        dg.setContentsMargins(0, 0, 0, 0)
        inner = _grid(DMR_FIELDS, self.spins, self._changed)
        dg.addWidget(inner)
        self.dmr_clean = QCheckBox(_tr("All targets hit"))
        self.dmr_clean.setToolTip(_tr("Every scoring target was hit inside the par time.\n"
                                  "Only then do the par-time points count towards the score."))
        self.dmr_clean.toggled.connect(self._changed)
        dg.addWidget(self.dmr_clean)
        dg.addStretch(1)
        v.addWidget(self.hf_box)
        v.addWidget(self.idpa_box)
        v.addWidget(self.dmr_box)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.time = QDoubleSpinBox()
        self.time.setRange(0.0, 9999.0)
        self.time.setDecimals(2)
        self.time.setSuffix(" s")
        self.time.setMaximumWidth(86)
        self.time.setToolTip(_tr("Time from the RO's shot timer. 0 = not entered, and the measured time is used."))
        self.time.valueChanged.connect(self._changed)
        self.rounds = QSpinBox()
        self.rounds.setRange(0, 999)
        self.rounds.setMaximumWidth(56)
        self.rounds.setToolTip(_tr("Rounds actually fired. Helps the detector pick the right number of shots,\n"
                               "and is what the result screen compares against the stage minimum."))
        self.rounds.valueChanged.connect(self._changed)
        self.min_shots = QSpinBox()
        self.min_shots.setRange(0, 999)
        self.min_shots.setMaximumWidth(68)
        self.min_shots.setSpecialValueText("-")
        self.min_shots.setToolTip(_tr("Rounds this stage requires as a minimum - a property of the stage, so it\n"
                                  "is the same for both shooters. The result screen shows it beside the shots\n"
                                  "fired, so a run that needed make-ups is obvious."))
        self.min_shots.valueChanged.connect(self._min_changed)
        self.pf = QComboBox()
        self.pf.addItems(["Minor", "Major"])
        self.pf.setMaximumWidth(84)
        self.pf.setToolTip(_tr("Power factor: changes what C and D hits are worth"))
        self.pf.currentIndexChanged.connect(self._changed)
        self.win = QCheckBox(_tr("Stage win"))
        self.win.setToolTip(_tr("Mark that this shooter won the stage.\n"
                            "The result card gets the lock-on treatment: range rings and a radar sweep behind\n"
                            "it, corner brackets closing in, sight ticks along the edges and a STAGE WIN badge."))
        self.win.toggled.connect(self._changed)
        self.dq = QCheckBox("DQ")
        self.dq.setToolTip(_tr("Disqualified – shown on the result screen"))
        self.dq.toggled.connect(self._changed)
        for lab, wdg in ((_tr("Time"), self.time), (_tr("Rounds"), self.rounds), (_tr("Min shots"), self.min_shots)):
            l = QLabel(lab)
            l.setStyleSheet("color:#9ab")
            row.addWidget(l)
            row.addWidget(wdg)
        self.pf_label = QLabel("PF")
        self.pf_label.setStyleSheet("color:#9ab")
        row.addWidget(self.pf_label)
        row.addWidget(self.pf)
        row.addWidget(self.win)
        row.addWidget(self.dq)
        row.addStretch(1)
        v.addLayout(row)

        prow = QHBoxLayout()
        prow.setSpacing(4)
        self.points_label = QLabel(_tr("Points"))
        self.points_label.setStyleSheet("color:#9ab")
        self.points = QDoubleSpinBox()
        self.points.setRange(-999, 9999)
        self.points.setDecimals(1)
        self.points.setMaximumWidth(86)
        self.points.setToolTip(_tr("Stage points. Normally worked out from the hits; untick to type the "
                               "official number from the scoreboard."))
        self.points.valueChanged.connect(self._changed)
        self.auto = QCheckBox(_tr("from hits"))
        self.auto.setToolTip(_tr("Keep the points in step with the hits above"))
        self.auto.toggled.connect(self._auto_toggled)
        prow.addWidget(self.points_label)
        prow.addWidget(self.points)
        prow.addWidget(self.auto)
        prow.addStretch(1)
        self.points_row = QWidget()
        self.points_row.setLayout(prow)
        v.addWidget(self.points_row)

        self.result = QLabel("")
        self.result.setWordWrap(True)
        v.addWidget(self.result)
        self._loading = False

    # ------------------------------------------------------------------ data
    def _who_changed(self, i):
        if self._loading or not self.tracks or not (0 <= i < len(self.tracks)):
            return
        self.set_tracks(self.tracks, self.sport, i)

    def set_project(self, project):
        """The stage minimum lives on the project, not the shooter: both shooters share it."""
        self.project = project
        self._loading = True
        self.min_shots.setValue(int(getattr(project, "min_shots", 0) or 0) if project else 0)
        self.min_shots.setEnabled(project is not None)
        self._loading = False

    def _min_changed(self, v):
        if self._loading or getattr(self, "project", None) is None:
            return
        self.project.min_shots = int(v)
        self.update_result()
        self.changed.emit()

    def set_tracks(self, tracks, sport: str, index=None):
        """Show the score of one of the stage's shooters.

        `index` picks a shooter; left out, the one already shown stays shown, so a refresh while
        typing doesn't jump to another shooter. Never emits `changed`.
        """
        self.tracks = list(tracks or [])
        if index is not None:
            self.index = index
        self.index = max(0, min(self.index, len(self.tracks) - 1)) if self.tracks else 0
        two = len(self.tracks) > 1
        self._loading = True
        self.who.setVisible(not two)
        self.who_box.setVisible(two)
        if two:
            names = [t.shooter.name() for t in self.tracks]
            if [self.who_box.itemText(i) for i in range(self.who_box.count())] != names:
                self.who_box.clear()
                self.who_box.addItems(names)
            self.who_box.setCurrentIndex(self.index)
        self._loading = False
        self.set_track(self.tracks[self.index] if self.tracks else None, sport)

    def set_track(self, track, sport: str):
        """Show this track's score. Safe to call from refresh(): it does not emit `changed`."""
        self._loading = True
        self.track, self.sport = track, sport
        hf = scoring.is_hit_factor(sport)
        dmr = scoring.is_points(sport)
        self.hf_box.setVisible(hf)
        self.idpa_box.setVisible(not hf and not dmr)
        self.dmr_box.setVisible(dmr)
        for w in (self.pf, self.pf_label, self.points_row):
            w.setVisible(hf)
        self.setEnabled(track is not None)
        if track is None:
            self.who.setText("–")
            self.result.setText("")
            self._loading = False
            return
        sh = track.shooter
        self.who.setText(sh.name())

        def put(w, value):
            """Don't write over a box being typed in: refresh() runs on every keystroke."""
            if not w.hasFocus():
                w.setValue(value)

        for attr, sp in self.spins.items():
            put(sp, int(getattr(sh, attr, 0)))
        put(self.time, float(sh.official_time or 0.0))
        put(self.rounds, int(sh.rounds_fired or 0))
        self.pf.setCurrentText(sh.power_factor or "Minor")
        self.dq.setChecked(bool(sh.dq))
        self.dmr_clean.setChecked(bool(getattr(sh, "dmr_all_hit", True)))
        self.win.setChecked(bool(getattr(sh, "stage_win", False)))
        put(self.points, float(sh.score))
        self.auto.setChecked(sh.score == 0 or abs(sh.score - scoring.ipsc_points(sh)) < 1e-6)
        self.points.setEnabled(not self.auto.isChecked())
        if hf and self.auto.isChecked():        # a stage scored from hits shows its points at once
            put(self.points, scoring.ipsc_points(sh))
            sh.score = float(self.points.value())
        self._loading = False
        self.update_result()

    def _auto_toggled(self, on):
        self.points.setEnabled(not on)
        self._changed()

    def _changed(self, *_):
        if self._loading or self.track is None:
            return
        sh = self.track.shooter
        for attr, sp in self.spins.items():      # the other sport's fields simply keep their values
            setattr(sh, attr, sp.value())
        if sh.steel > sh.alpha:                  # one popper more than there are alphas: it is an alpha too
            self._loading = True
            if self.sender() is self.spins["steel"]:
                sh.alpha = sh.steel
                self.spins["alpha"].setValue(sh.alpha)
            else:
                sh.steel = sh.alpha
                self.spins["steel"].setValue(sh.steel)
            self._loading = False
        sh.official_time = float(self.time.value())
        sh.rounds_fired = int(self.rounds.value())
        sh.power_factor = self.pf.currentText()
        sh.dq = self.dq.isChecked()
        sh.stage_win = self.win.isChecked()
        sh.dmr_all_hit = self.dmr_clean.isChecked()
        if scoring.is_hit_factor(self.sport) and self.auto.isChecked():
            self._loading = True                       # keep the points in step with the hits
            self.points.setValue(scoring.ipsc_points(sh))
            self._loading = False
        sh.score = float(self.points.value())
        self.update_result()
        self.changed.emit()

    def update_result(self):
        """The live result line under the fields."""
        tr, sh = self.track, self.track.shooter if self.track else None
        if tr is None:
            return
        if self.dq.isChecked():
            self.result.setText(_tr("<span style='color:#e5484d;font-weight:bold'>DQ – no result</span>"))
            return
        t = tr.result_time()
        if scoring.is_hit_factor(self.sport):
            pts = float(sh.score)
            best = 5 * sh.scored_rounds
            pct = _tr(" of {0} ({1:.0f}%)", best, 100 * pts / best) if best else ""
            hf = tr.hit_factor()
            self.result.setText(_tr("<b>{0:g}</b> points{1} · <b>{2:.4f}</b> hit factor", pts, pct, hf)
                                + (_tr(" over {0:.2f} s", t) if t > 0 else _tr(" – no time yet")))
        elif scoring.is_points(self.sport):
            pr = getattr(self, "project", None)
            lim = float(getattr(pr, "dmr_time_limit", 0.0) or 0.0)
            fac = float(getattr(pr, "dmr_time_factor", 1.0) or 1.0)
            hitp = scoring.dmr_hit_points(sh)
            bonus = scoring.dmr_time_points(tr, lim, fac)
            why = ""
            if lim and not bonus:
                why = (_tr(" – no par-time points: not all targets hit") if not sh.dmr_all_hit else
                       (_tr(" – no par-time points: over the round limit") if sh.dmr_excess else
                        _tr(" – no par-time points: over the par time")))
            self.result.setText(_tr("<b>{0:.2f}</b> points · {1:g} from hits", hitp + bonus, hitp)
                                + (_tr(" + <b>{0:.1f}</b> par-time for {1:.2f} s left", bonus, lim - t) if bonus else why)
                                + (f" · {t:.2f} s" if t > 0 else _tr(" – no time yet")))
        else:
            pen = scoring.idpa_penalty_seconds(sh)
            total = t + pen if t > 0 else 0.0
            down = scoring.idpa_points_down(sh)
            self.result.setText(_tr("<b>{0:.2f} s</b> final · {1:.2f} s raw + <b>{2:.2f} s</b> penalties "
                                    "({3} down)", total, t, pen, down) if t > 0 else _tr("No time yet"))
