"""The match window: the stages of a match in order, and everything else that goes in the film.

A separate window on purpose. The analysis page is where the detailed work happens and it is busy
enough; a match is a different job - arranging, not analysing - and clicking a stage here opens it in
the ordinary editor rather than duplicating any of it.

Undo and autosave come from ipsc/history.py and ipsc/autosave.py, which work on plain JSON state and
know nothing about matches, so there is nothing match-specific in either.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Optional

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QAction, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QListWidget,
                               QApplication, QDoubleSpinBox, QSlider,
                               QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QProgressDialog, QPushButton,
                               QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..i18n import N_, tr as _tr
from .. import applog, autosave, history as hist, match_preset, outputs
from .. import audio_track, waveform
from ..match import KIND_CLIP, KIND_STAGE, SUFFIX, Match, default_name
from ..models import Project
from ..match_preview import Preview, Timeline, forget
from .export_dialog import ExportDialog  # noqa: F401  (kept for parity of output settings)
from .part_tab import PartTab
from .timeline_widget import TimelineWidget

VIDEO_FILTER = _tr("Video (*.mp4 *.mov *.m4v *.avi *.mkv);;All files (*)")
STAGE_FILTER = _tr("IPSC analysis (*.ipsc.json *.json);;All files (*)")
MATCH_FILTER = _tr("IPSC match (*{0});;All files (*)", SUFFIX)

COLS = ["", _tr("Name"), _tr("Kind"), _tr("From"), _tr("To"), _tr("Level"), ""]


class MatchExportDialog(QDialog):
    """How the film is encoded. Nothing about what is in it - that belongs in the match window."""

    def __init__(self, match: Match, seconds: float = 0.0, parent=None):
        super().__init__(parent)
        self.m = match
        self.seconds = max(0.0, float(seconds))
        self.setWindowTitle(_tr("Export match"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)

        f = QFormLayout()
        from PySide6.QtWidgets import QComboBox, QSlider
        self.preset = QComboBox()
        for p in outputs.PRESETS:
            if p.key != "custom":
                self.preset.addItem(p.name, p.key)
        self.preset.setCurrentIndex(max(0, self.preset.findData(match.export.preset or "youtube")))
        f.addRow(_tr("Where it is going"), self.preset)

        # only rates this footage can actually produce: going above the slowest clip would mean
        # duplicating frames that were never filmed
        from ..match_export import source_rates
        self.rates = source_rates(match)
        self.fps = QComboBox()
        for v in outputs.fps_choices(self.rates):
            self.fps.addItem(_tr("{0} fps", v), v)
        want = int(getattr(match.export, "fps", 0) or 0)
        i = self.fps.findData(want)
        self.fps.setCurrentIndex(i if i >= 0 else self.fps.count() - 1)
        f.addRow(_tr("Frame rate"), self.fps)
        self.fps.currentIndexChanged.connect(self._update)

        self.quality = QComboBox()
        for crf, name, _note in outputs.QUALITY_STEPS:
            self.quality.addItem(f"{name}", crf)
        i = self.quality.findData(int(match.export.crf or 20))
        if i < 0:                                   # an older project may hold an in-between value
            i = self.quality.findData(min((c for c, _n, _x in outputs.QUALITY_STEPS),
                                          key=lambda c: abs(c - int(match.export.crf or 20))))
        self.quality.setCurrentIndex(max(0, i))
        f.addRow(_tr("Quality"), self.quality)
        lay.addLayout(f)

        self.what = QLabel("")
        self.what.setWordWrap(True)
        self.what.setStyleSheet("color:#cbd6e2")
        lay.addWidget(self.what)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#9ab")
        lay.addWidget(self.note)
        self.preset.currentIndexChanged.connect(self._update)
        self.quality.currentIndexChanged.connect(self._update)
        self._update()

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Export…"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _spec(self):
        p = next((x for x in outputs.PRESETS if x.key == self.preset.currentData()), None)
        fps = float(self.fps.currentData() or 30)
        if p is None:
            return 1920, 1080, fps
        if p.aspect == "9:16":
            from ..vertical import REEL_H, REEL_W
            return REEL_W, REEL_H, fps
        h = int(p.height or 1080)
        w = int(round(h * 16 / 9))
        return w - (w % 2), h, fps

    def _update(self):
        crf = int(self.quality.currentData())
        w, h, fps = self._spec()
        p = next((x for x in outputs.PRESETS if x.key == self.preset.currentData()), None)
        size = ""
        if self.seconds > 0:
            kbps = outputs.quality_kbps(crf, w, h, fps)
            mb = kbps * self.seconds / 8 / 1024
            size = _tr("  Roughly {0:.0f}–{1:.0f} MB for {2:.0f} s of film.", mb, mb * 1.6, self.seconds)
        self.what.setText(_tr("{0}×{1} at {2:g} fps.{3}", w, h, fps, size))
        extra = ""
        if p is not None and p.key == "instagram":
            extra = (_tr("  Instagram does not push a reel over 3 minutes to people who do not already follow "
                     "you, so a long match may be worth splitting."))
            if fps < 30:
                extra += (_tr("  It also asks for at least 30 fps, and this footage is {0:g} - the only way "
                              "to reach 30 would be to duplicate frames that were never filmed, which "
                              "judders on a pan. It will still upload.", fps))
        cap = outputs.fps_ceiling(self.rates)
        if self.rates and cap < 60:
            slow = min(self.rates)
            extra += (_tr("  Frame rate is capped at {0} because the slowest clip in the match is {1:g} fps.", cap,
                          slow))
        self.note.setText(_tr("{0} Quality is the encoder's constant-rate factor: it aims for a consistent "
                              "look rather than a fixed bitrate, so a still stage costs little and a "
                              "whip-pan costs more. Each step down roughly halves the file.",
                              outputs.quality_note(crf))
                          + extra)

    def apply(self):
        m = self.m
        key = self.preset.currentData()
        p = next((x for x in outputs.PRESETS if x.key == key), None)
        m.export.preset = key
        m.export.crf = int(self.quality.currentData())
        m.export.fps = int(self.fps.currentData() or 0)
        if p is not None:
            m.export.max_height = p.height
            m.export.aspect = p.aspect


class PresetDialog(QDialog):
    """What the preset is called, and which clips go along."""

    def __init__(self, match: Match, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Save as preset"))
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        self.name = QLineEdit(match.club or match.name)
        f.addRow(_tr("Name"), self.name)
        what = QLabel(_tr("The preset keeps the title card with its sponsors, the transitions, the stage cards and the export "
                          "choices, but not the stages. The match's name, club and date in the titles are filled in with the next one's."))
        what.setWordWrap(True)
        f.addRow(what)
        self.music = QCheckBox(_tr("Take the music and the sound levels along"))
        self.music.setVisible(bool(match.audio.path))
        self.clips = []
        for e in match.entries:
            if e.kind == KIND_CLIP:
                at = match_preset.where(match, e)
                c = QCheckBox(f"{e.display()}  ({_tr('first') if at == 0 else _tr('last') if at == match_preset.LAST else _tr('after stage {0}', at)})")
                c.setChecked(at in (0, match_preset.LAST))
                self.clips.append((c, e))
        if self.clips:
            f.addRow(QLabel(_tr("Clips to take along, such as an intro and an outro:")))
            for c, _e in self.clips:
                f.addRow(c)
        f.addRow(self.music)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        ok = bb.button(QDialogButtonBox.Save)
        ok.setEnabled(bool(self.name.text().strip()))
        self.name.textChanged.connect(lambda t: ok.setEnabled(bool(t.strip())))

    def chosen(self):
        return [e for c, e in self.clips if c.isChecked()]


class MatchWindow(QMainWindow):
    """One match. `open_stage` is handed in by the editor so this window never imports it."""

    def __init__(self, parent=None, open_stage: Optional[Callable[[str], None]] = None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Match"))
        self.resize(940, 620)
        self.m = Match()
        self.path = ""
        self.open_stage = open_stage
        self._pv = None
        self._playing = False
        self._play_from = 0.0
        self._play_clock = QElapsedTimer()
        self._play_timer = QTimer(self)
        self._play_timer.timeout.connect(self._play_tick)
        self.history = hist.History()
        self._pending = None
        self._player = audio_track.Player()
        self._mix = None
        self._mix_sig = None
        self._warm = None                 # the thread getting things ready in the background
        self._warm_sig = None
        self._warm_timer = QTimer(self)   # settles before starting, so typing does not thrash it
        self._warm_timer.setSingleShot(True)
        self._warm_timer.setInterval(900)
        self._warm_timer.timeout.connect(self._warm_up)
        self._loading = False
        self._build()
        self.saver = autosave.AutoSaver(self._body, key="match", interval=45.0)
        self._refresh()

    # ----------------------------------------------------------------- ui
    def _build(self):
        w = QWidget()
        v = QVBoxLayout(w)
        head = QFormLayout()
        self.name = QLineEdit()
        self.club = QLineEdit()
        self.date = QLineEdit()
        self.date.setPlaceholderText("e.g. 2026-12-20")
        for lab, e in ((_tr("Match"), self.name), (_tr("Club"), self.club), (_tr("Date"), self.date)):
            e.textEdited.connect(self._head_edited)
            head.addRow(lab, e)
        v.addLayout(head)

        # the film at the playhead, and the strip you scrub and edit on
        self.preview = QLabel()
        self.preview.setMinimumHeight(190)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background:#0b0e12; border:1px solid #2a3542;")
        self.preview.setText(_tr("Scrub the timeline to see the film"))
        v.addWidget(self.preview, 1)
        bar = QHBoxLayout()
        self.play_btn = QPushButton(_tr("▶  Play"))
        self.play_btn.setMaximumWidth(110)
        self.play_btn.setToolTip(_tr("Play the whole film from the playhead, so you can check it before "
                                 "exporting. The picture is the real overlay; there is no sound here."))
        self.play_btn.clicked.connect(self.toggle_play)
        self.at = QLabel("")
        self.at.setStyleSheet("color:#9ab")
        self.play_sound = QCheckBox(_tr("Sound"))
        self.play_sound.setChecked(True)
        self.play_sound.setToolTip(_tr("Play the film's sound as well as its pictures. The mix is "
                                   "prepared the first time you press play."))
        self.play_sound.toggled.connect(self._sound_toggled)
        bar.addWidget(self.play_btn)
        bar.addWidget(self.play_sound)
        bar.addWidget(self.at, 1)
        v.addLayout(bar)
        self.timeline = TimelineWidget()
        self.timeline.scrubbed.connect(self._scrubbed)
        self.timeline.scrubbed.connect(self._user_scrubbed)
        self.timeline.starting.connect(self.begin_edit)   # before the drag changes anything
        self.timeline.changed.connect(self._timeline_edit)
        self.timeline.picked.connect(self._picked)
        v.addWidget(self.timeline)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (0, 2, 3, 4, 5, 6):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.itemDoubleClicked.connect(lambda _i: self.open_selected())
        self.table.itemChanged.connect(self._renamed)   # once; _refresh guards with _loading
        self.table.currentCellChanged.connect(self._row_chosen)
        tabs = QTabWidget()
        tabs.addTab(self.table, _tr("Clips && stages"))
        self.part = PartTab(self)
        tabs.addTab(self.part, _tr("Transition && card"))
        tabs.addTab(self._title_panel(), _tr("Title card"))
        tabs.addTab(self._audio_panel(), _tr("Audio"))
        tabs.setMaximumHeight(312)      # the title card form needs the room; less clips its rows
        v.addWidget(tabs)

        row = QHBoxLayout()
        for text, slot, tip in (
                (_tr("Add stage…"), self.add_stage, _tr("Add a stage you have already analysed and saved")),
                (_tr("New stage…"), self.new_stage, _tr("Make an empty stage beside this match and open it")),
                (_tr("Add clip…"), self.add_clip, _tr("A video that is not a stage: an outro, bloopers, a drone pass")),
                (_tr("Open"), self.open_selected, _tr("Open the selected stage in the analysis window")),
                (_tr("Remove"), self.remove_selected, _tr("Take it out of the match (the file is left alone)")),
                (_tr("Up"), lambda: self.nudge(-1), _tr("Move it earlier in the film")),
                (_tr("Down"), lambda: self.nudge(1), _tr("Move it later in the film")),
                (_tr("Relink…"), self.relink_selected, _tr("Point this entry at the file's new home"))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        ex = QPushButton(_tr("Export match…"))
        ex.clicked.connect(self.export)
        row.addWidget(ex)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setStyleSheet("color:#9ab")
        v.addWidget(self.status)
        self.setCentralWidget(w)

        def act(menu, text, slot, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(slot)
            menu.addAction(a)
            self.addAction(a)
            return a

        m = self.menuBar().addMenu(_tr("&File"))
        act(m, _tr("New match"), self.new_match, "Ctrl+N")
        act(m, _tr("Open match…"), self.open_match, "Ctrl+O")
        act(m, _tr("Save match"), self.save, "Ctrl+S")
        act(m, _tr("Save match as…"), lambda: self.save(True), "Ctrl+Shift+S")
        m.addSeparator()
        act(m, _tr("Export match…"), self.export)
        ps = self.menuBar().addMenu(_tr("&Presets"))
        ps.aboutToShow.connect(lambda: self._fill_presets(ps))
        self.presets_menu = ps
        b = QPushButton(_tr("Presets"))
        b.setToolTip(_tr("Keep the title card, sponsors, transitions, cards and export choices for the next match"))
        b.setMenu(ps)
        row.insertWidget(row.count() - 1, b)
        e = self.menuBar().addMenu(_tr("&Edit"))
        self.act_undo = act(e, _tr("Undo"), self.undo, "Ctrl+Z")
        self.act_redo = act(e, _tr("Redo"), self.redo, "Ctrl+Shift+Z")

    # ------------------------------------------------------------- history
    def _state(self) -> dict:
        return self.m.state()

    def _body(self) -> str:
        self.m.history = self.history.to_blob()
        return self.m.to_json()

    def begin_edit(self, label="edit"):
        if self._pending is None and not self._loading:
            self._pending = (self._state(), label)

    def commit_edit(self):
        if not self._pending:
            return
        old, label = self._pending
        self._pending = None
        if self.history.push(old, self._state(), label):
            self.saver.touch()
        self._update_actions()

    def _apply_state(self, state: dict):
        base, blob = self.m.base_dir, self.m.history
        self.m = Match.from_json(json.dumps(state), base)
        self.m.history = blob
        self._refresh()

    def undo(self):
        self._pending = None
        s = self.history.undo(self._state())
        if s is None:
            self.status.setText(_tr("Nothing left to undo."))
            return
        self._apply_state(s)
        self.saver.touch()

    def redo(self):
        self._pending = None
        s = self.history.redo(self._state())
        if s is None:
            self.status.setText(_tr("Nothing to redo."))
            return
        self._apply_state(s)
        self.saver.touch()

    def _update_actions(self):
        self.act_undo.setEnabled(self.history.can_undo())
        self.act_redo.setEnabled(self.history.can_redo())

    # --------------------------------------------------------------- edits
    def _head_edited(self):
        self.begin_edit(N_("match details"))
        self.m.name = self.name.text().strip()
        self.m.club = self.club.text().strip()
        self.m.date = self.date.text().strip()
        self.commit_edit()

    def _row(self) -> int:
        return self.table.currentRow()

    def add_stage(self):
        start = self.m.base_dir or ""
        files, _ = QFileDialog.getOpenFileNames(self, _tr("Add stages"), start, STAGE_FILTER)
        if not files:
            return
        self.begin_edit(N_("add stage"))
        for f in files:
            self.m.add_stage(f)
        self.commit_edit()
        self._refresh()

    def new_stage(self):
        if not self.path:
            QMessageBox.information(self, _tr("Save the match first"),
                                    _tr("Save the match somewhere first, so the new stage can go beside it."))
            return
        name, _ = QFileDialog.getSaveFileName(self, _tr("New stage"), self.m.base_dir, STAGE_FILTER)
        if not name:
            return
        if not name.endswith(".json"):
            name += ".ipsc.json"
        autosave.atomic_write(name, Project().to_json())
        self.begin_edit(N_("new stage"))
        self.m.add_stage(name)
        self.commit_edit()
        self._refresh()
        if self.open_stage:
            self.open_stage(name)

    def add_clip(self):
        files, _ = QFileDialog.getOpenFileNames(self, _tr("Add clips"), self.m.base_dir or "", VIDEO_FILTER)
        if not files:
            return
        self.begin_edit(N_("add clip"))
        for f in files:
            self.m.add_clip(f, label=os.path.splitext(os.path.basename(f))[0])
        self.commit_edit()
        self._refresh()

    def open_selected(self):
        i = self._row()
        if i < 0:
            return
        e = self.m.entries[i]
        if e.kind != KIND_STAGE:
            QMessageBox.information(self, _tr("Not a stage"),
                                    _tr("That is an extra clip, not an analysed stage, so there is nothing "
                                    "to open in the analysis window."))
            return
        if not e.exists(self.m.base_dir):
            QMessageBox.warning(self, _tr("File missing"), _tr("That stage file is not where the match expects it. "
                                                      "Use Relink to point at its new home."))
            return
        if self.open_stage:
            self.open_stage(e.abs_path(self.m.base_dir))

    def remove_selected(self):
        i = self._row()
        if i < 0:
            return
        self.begin_edit(N_("remove entry"))
        self.m.remove(i)
        self.commit_edit()
        self._refresh()
        self.table.selectRow(min(i, self.table.rowCount() - 1))

    def nudge(self, d: int):
        i = self._row()
        if i < 0:
            return
        j = max(0, min(len(self.m.entries) - 1, i + d))
        if i == j:
            return
        self.begin_edit("reorder")
        self.m.move(i, j)
        self.commit_edit()
        self._refresh()
        self.table.selectRow(j)

    def relink_selected(self):
        i = self._row()
        if i < 0:
            return
        e = self.m.entries[i]
        filt = STAGE_FILTER if e.kind == KIND_STAGE else VIDEO_FILTER
        f, _ = QFileDialog.getOpenFileName(self, _tr("Find this entry"), self.m.base_dir or "", filt)
        if not f:
            return
        self.begin_edit("relink")
        self.m.relink(e, f)
        self.commit_edit()
        self._refresh()

    # --------------------------------------------------------------- table
    def _refresh(self):
        self._loading = True
        self.name.setText(self.m.name)
        self.club.setText(self.m.club)
        self.date.setText(self.m.date)
        self.table.setRowCount(len(self.m.entries))
        for r, e in enumerate(self.m.entries):
            tick = QCheckBox()
            tick.setChecked(e.include)
            tick.setToolTip(_tr("Include this in the next export"))
            tick.toggled.connect(lambda v, _e=e: self._set(_e, "include", v, "include"))
            self.table.setCellWidget(r, 0, tick)

            name = QTableWidgetItem(e.display(self.m.base_dir))
            if e.kind == KIND_CLIP:
                name.setFlags(name.flags() | Qt.ItemIsEditable)
                name.setToolTip(_tr("Double-click the Name cell to rename this clip - it is your own label."))
            self.table.setItem(r, 1, name)
            self.table.setItem(r, 2, QTableWidgetItem(_tr("Stage") if e.kind == KIND_STAGE else _tr("Clip")))

            if e.kind == KIND_CLIP:
                for col, attr, tip in ((3, "trim_in", _tr("Drop this many seconds from the start")),
                                       (4, "trim_out", _tr("Stop here, in seconds from the clip's start; "
                                                       "0 runs to the end"))):
                    sp = QDoubleSpinBox()
                    sp.setRange(0.0, 36000.0)
                    sp.setDecimals(2)
                    sp.setSuffix(" s")
                    sp.setToolTip(tip)
                    sp.setValue(float(getattr(e, attr)))
                    sp.valueChanged.connect(lambda v, _e=e, _a=attr: self._set(_e, _a, float(v), "trim"))
                    self.table.setCellWidget(r, col, sp)
            else:
                for col in (3, 4):
                    self.table.removeCellWidget(r, col)          # left by a clip that stood here before
                    it = QTableWidgetItem("—")
                    it.setToolTip(_tr("A stage is trimmed in its own export settings."))
                    self.table.setItem(r, col, it)

            gain = QDoubleSpinBox()
            gain.setRange(0.0, 2.0)
            gain.setSingleStep(0.05)
            gain.setDecimals(2)
            gain.setToolTip(_tr("Sound level for this entry: 1.00 as recorded, 0 silent, above 1 louder."))
            gain.setValue(float(e.gain))
            gain.valueChanged.connect(lambda v, _e=e: self._set(_e, "gain", float(v), "level"))
            self.table.setCellWidget(r, 5, gain)

            miss = QTableWidgetItem(_tr("missing") if not e.exists(self.m.base_dir) else "")
            self.table.setItem(r, 6, miss)
        self._loading = False       # _renamed ignores everything until this point
        r = self._row()
        self.part.load(self.m.entries[r] if 0 <= r < len(self.m.entries) else None)
        self._warm_later()          # get the sound ready in the background, before play is pressed
        i = self.m.intro
        self.intro_on.setChecked(bool(i.enabled))
        self.intro_title.setText(i.title)
        self.intro_sub.setText(i.subtitle)
        self.intro_img.setText(i.image)
        self.intro_secs.setValue(float(i.seconds or 4.0))
        self.intro_align.setCurrentIndex(max(0, self.intro_align.findData(i.text_align)))
        self.title_size.setValue(float(i.title_size) * 100)
        self.sub_size.setValue(float(i.sub_size) * 100)
        self.title_x.setValue(float(i.title_x) * 100)
        self.title_y.setValue(float(i.title_y) * 100)
        self.sub_x.setValue(float(i.sub_x) * 100)
        self.sub_y.setValue(float(i.sub_y) * 100)
        self.intro_font.setCurrentIndex(max(0, self.intro_font.findData(i.font)))
        self.text_anim.setCurrentIndex(max(0, self.text_anim.findData(i.text_anim)))
        self.anim_ms.setValue(float(i.anim_ms))
        self.img_fit.setCurrentIndex(max(0, self.img_fit.findData(i.image_fit)))
        self.img_scale.setValue(float(i.image_scale) * 100)
        self.img_anim.setCurrentIndex(max(0, self.img_anim.findData(i.image_anim)))
        self.img_dim.setValue(float(i.image_dim) * 100)
        self.logo_h.setValue(float(getattr(i, "logo_h", 0.11)) * 100)
        self.logo_y.setValue(float(getattr(i, "logo_y", 0.86)) * 100)
        self.logo_gap.setValue(float(getattr(i, "logo_gap", 0.025)) * 100)
        self.logo_band.setChecked(bool(getattr(i, "logo_band", True)))
        self.logo_anim.setCurrentIndex(max(0, self.logo_anim.findData(getattr(i, "logo_anim", "fade"))))
        self._fill_logos()
        a = self.m.audio
        self.audio_path.setText(a.path)
        self.sl_clips.setValue(int(round(float(a.clips) * 100)))
        self.sl_music.setValue(int(round(float(a.gain) * 100)))
        self.sl_master.setValue(int(round(float(a.master) * 100)))
        for lab, val in ((self.lab_clips, a.clips), (self.lab_music, a.gain), (self.lab_master, a.master)):
            lab.setText(f"{float(val) * 100:.0f} %")
        self.audio_in.setValue(float(a.fade_in))
        self.audio_out.setValue(float(a.fade_out))
        self.audio_duck.setChecked(bool(a.duck))
        self.audio_loop.setChecked(bool(getattr(a, "loop", True)))
        self._show_placing()
        bits = [f"{e.display()}: {float(e.gain) * float(a.clips) * 100:.0f} %"
                for e in self.m.ordered()]
        self.clip_levels.setText(("  ·  ".join(bits) or _tr("nothing ticked"))
                                 + _tr("  (set each one in the Clips && stages tab)"))
        self.stop_play()
        self._drop_preview()           # entries may have changed underneath it
        forget()                       # a stage may have been re-analysed and be a different length
        self.timeline.set_match(self.m)
        n = len(self.m.ordered())
        miss = len(self.m.missing())
        self.status.setText(_tr("{0} of {1} ticked for export", n, len(self.m.entries))
                            + (_tr(" · {0} {0|file|files} missing", miss) if miss else ""))
        self._update_actions()
        self.setWindowTitle(_tr("Match – {0}", self.m.name or default_name(self.path) if self.path else _tr('untitled')))

    # --------------------------------------------------- what is in the film
    def _title_panel(self) -> QWidget:
        """The title card lives here, not in the export dialog: it is content, not encoding."""
        from ..intro_card import FONTS, IMAGE_ANIMS, IMAGE_FITS, TEXT_ANIMS
        w = QWidget()
        f = QFormLayout(w)
        f.setVerticalSpacing(4)

        def num(lo, hi, suffix="", step=1.0, dec=0, width=72):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(dec)
            sp.setSingleStep(step)
            sp.setSuffix(suffix)
            sp.setMaximumWidth(width)
            return sp

        def combo(items, width=150):
            c = QComboBox()
            for k, lab in items:
                c.addItem(lab, k)
            c.setMaximumWidth(width)
            return c

        def row(*widgets):
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            for x in widgets:
                h.addWidget(QLabel(x) if isinstance(x, str) else x, 1 if isinstance(x, QLineEdit) else 0)
            h.addStretch(1)
            holder = QWidget()
            holder.setLayout(h)
            return holder

        self.intro_on = QCheckBox(_tr("Open the film with a title card"))
        self.intro_on.toggled.connect(lambda v: self._intro_set("enabled", v))
        self.intro_secs = num(0.5, 30.0, " s", 0.5, 1)
        self.intro_secs.valueChanged.connect(lambda v: self._intro_set("seconds", float(v)))
        f.addRow(row(self.intro_on, _tr("   On screen"), self.intro_secs))

        self.intro_title = QLineEdit()
        self.intro_title.setToolTip(_tr("{0} are filled in from the match", "{match} {club} {date}"))
        self.intro_title.textEdited.connect(lambda t: self._intro_set("title", t.strip()))
        self.title_size = num(20, 400, " %", 5)
        self.title_size.valueChanged.connect(lambda v: self._intro_set("title_size", float(v) / 100.0))
        self.title_x = num(0, 100, " %", 1)
        self.title_y = num(0, 100, " %", 1)
        self.title_x.valueChanged.connect(lambda v: self._intro_set("title_x", float(v) / 100.0))
        self.title_y.valueChanged.connect(lambda v: self._intro_set("title_y", float(v) / 100.0))
        f.addRow(_tr("Title"), row(self.intro_title, _tr("Size"), self.title_size,
                              "  X", self.title_x, "Y", self.title_y))

        self.intro_sub = QLineEdit()
        self.intro_sub.textEdited.connect(lambda t: self._intro_set("subtitle", t.strip()))
        self.sub_size = num(20, 400, " %", 5)
        self.sub_size.valueChanged.connect(lambda v: self._intro_set("sub_size", float(v) / 100.0))
        self.sub_x = num(0, 100, " %", 1)
        self.sub_y = num(0, 100, " %", 1)
        self.sub_x.valueChanged.connect(lambda v: self._intro_set("sub_x", float(v) / 100.0))
        self.sub_y.valueChanged.connect(lambda v: self._intro_set("sub_y", float(v) / 100.0))
        f.addRow(_tr("Subtitle"), row(self.intro_sub, _tr("Size"), self.sub_size,
                                 "  X", self.sub_x, "Y", self.sub_y))

        self.intro_font = combo(FONTS, 170)
        self.intro_font.currentIndexChanged.connect(
            lambda _i: self._intro_set("font", self.intro_font.currentData()))
        self.intro_align = combo([("left", _tr("Left")), ("center", _tr("Centred")), ("right", _tr("Right"))], 110)
        self.intro_align.currentIndexChanged.connect(
            lambda _i: self._intro_set("text_align", self.intro_align.currentData()))
        self.text_anim = combo(TEXT_ANIMS, 160)
        self.text_anim.currentIndexChanged.connect(
            lambda _i: self._intro_set("text_anim", self.text_anim.currentData()))
        self.anim_ms = num(100, 4000, " ms", 50, 0, 90)
        self.anim_ms.valueChanged.connect(lambda v: self._intro_set("anim_ms", int(v)))
        f.addRow(_tr("Text"), row(self.intro_font, self.intro_align,
                             _tr("  Animation"), self.text_anim, self.anim_ms))

        self.intro_img = QLineEdit()
        self.intro_img.setPlaceholderText(_tr("optional background picture"))
        self.intro_img.textEdited.connect(lambda t: self._intro_set("image", t.strip()))
        pick = QPushButton(_tr("Choose…"))
        pick.clicked.connect(self._pick_image)
        fitbtn = QPushButton(_tr("Fit…"))
        fitbtn.setToolTip(_tr("See the cover in every export format and choose how it is fitted"))
        fitbtn.clicked.connect(lambda: self._fit_cover(self.intro_img.text().strip(), force=True))
        clear = QPushButton(_tr("Clear"))
        clear.clicked.connect(lambda: (self.intro_img.setText(""), self._intro_set("image", "")))
        f.addRow(_tr("Picture"), row(self.intro_img, pick, fitbtn, clear))

        self.img_fit = combo(IMAGE_FITS, 130)
        self.img_fit.currentIndexChanged.connect(
            lambda _i: self._intro_set("image_fit", self.img_fit.currentData()))
        self.img_scale = num(20, 400, " %", 5)
        self.img_scale.valueChanged.connect(lambda v: self._intro_set("image_scale", float(v) / 100.0))
        self.img_anim = combo(IMAGE_ANIMS, 150)
        self.img_anim.currentIndexChanged.connect(
            lambda _i: self._intro_set("image_anim", self.img_anim.currentData()))
        self.img_dim = num(0, 100, " %", 5)
        self.img_dim.setToolTip(_tr("How far the picture is darkened so the words stay readable."))
        self.img_dim.valueChanged.connect(lambda v: self._intro_set("image_dim", float(v) / 100.0))
        f.addRow("", row(self.img_fit, _tr("Size"), self.img_scale,
                         _tr("  Motion"), self.img_anim, _tr("  Darken"), self.img_dim))

        # --- sponsors ------------------------------------------------------
        self.logo_list = QListWidget()
        self.logo_list.setMaximumHeight(74)
        self.logo_list.setToolTip(_tr("Logos laid out in a row across the card, in this order. "
                                  "Each keeps its own shape; the row is sized by height."))
        add = QPushButton(_tr("Add…"))
        add.clicked.connect(self._add_logos)
        rem = QPushButton(_tr("Remove"))
        rem.clicked.connect(self._remove_logo)
        up = QPushButton("←")
        up.setMaximumWidth(34)
        up.setToolTip(_tr("Move this logo earlier in the row"))
        up.clicked.connect(lambda: self._move_logo(-1))
        dn = QPushButton("→")
        dn.setMaximumWidth(34)
        dn.setToolTip(_tr("Move this logo later in the row"))
        dn.clicked.connect(lambda: self._move_logo(1))
        btns = QVBoxLayout()
        for b in (add, rem):
            btns.addWidget(b)
        btns.addStretch(1)
        bw = QWidget()
        bw.setLayout(btns)
        lrow = QHBoxLayout()
        lrow.addWidget(self.logo_list, 1)
        lrow.addWidget(bw)
        lw = QWidget()
        lw.setLayout(lrow)
        f.addRow(_tr("Sponsors"), lw)

        self.logo_h = num(3, 40, " %", 1)
        self.logo_h.setToolTip(_tr("How tall each logo is, against the height of the card."))
        self.logo_h.valueChanged.connect(lambda v: self._intro_set("logo_h", float(v) / 100.0))
        self.logo_y = num(0, 100, " %", 1)
        self.logo_y.setToolTip(_tr("Where the row sits, measured from the top of the frame."))
        self.logo_y.valueChanged.connect(lambda v: self._intro_set("logo_y", float(v) / 100.0))
        self.logo_gap = num(0, 20, " %", 1)
        self.logo_gap.valueChanged.connect(lambda v: self._intro_set("logo_gap", float(v) / 100.0))
        self.logo_band = QCheckBox(_tr("Strip behind"))
        self.logo_band.setToolTip(_tr("A dark band behind the row, so pale logos still read."))
        self.logo_band.toggled.connect(lambda v: self._intro_set("logo_band", bool(v)))
        self.logo_anim = combo(TEXT_ANIMS, 150)
        self.logo_anim.currentIndexChanged.connect(
            lambda _i: self._intro_set("logo_anim", self.logo_anim.currentData()))
        f.addRow("", row(up, dn, _tr("  Height"), self.logo_h, "Y", self.logo_y,
                         _tr("Gap"), self.logo_gap, "  ", self.logo_band, self.logo_anim))

        hint = QLabel(_tr("The card is the first block on the timeline — scrub across it to watch the "
                      "animation. X and Y are measured from the top left of the frame."))
        hint.setStyleSheet("color:#9ab")
        f.addRow(hint)
        return w

    def _warm_file(self, path: str):
        """Read a file's shape in the background, so the lane draws the moment it appears."""
        if not path:
            return
        import threading
        threading.Thread(target=lambda: waveform.envelope(path), daemon=True).start()

    def _show_placing(self):
        """Say in words where the music sits, since the block on the timeline is small."""
        a = self.m.audio if self.m else None
        if a is None or not a.path:
            self.audio_where.setText(_tr("No music chosen"))
            return
        full = waveform.seconds(a.path)
        if full <= 0:
            self.audio_where.setText(_tr("That track has no sound in it"))
            return
        keep = max(0.0, full - max(0.0, a.trim_in) - max(0.0, a.trim_out))
        bits = [_tr("starts at {0:.1f} s", a.start), _tr("{0:.1f} s of {1:.1f} s used", keep, full)]
        if a.trim_in > 0.05:
            bits.append(_tr("{0:.1f} s off the head", a.trim_in))
        if a.trim_out > 0.05:
            bits.append(_tr("{0:.1f} s off the tail", a.trim_out))
        self.audio_where.setText(" · ".join(bits) + _tr("   (drag the green block to move or trim it)"))

    def _reset_music(self):
        if not self.m:
            return
        self.begin_edit(N_("reset the music"))      # the label belongs on begin, not commit
        a = self.m.audio
        a.start, a.trim_in, a.trim_out = 0.0, 0.0, 0.0
        self.commit_edit()
        self.timeline.update()
        self._show_placing()

    def _audio_panel(self) -> QWidget:
        """Everything the film sounds like, on sliders - levels are easier to feel than to type."""
        w = QWidget()
        f = QFormLayout(w)
        f.setVerticalSpacing(4)

        def slider(lo, hi, tip):
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(int(lo * 100), int(hi * 100))
            sl.setMinimumWidth(190)
            sl.setToolTip(tip)
            lab = QLabel("")
            lab.setMinimumWidth(52)
            h.addWidget(sl)
            h.addWidget(lab)
            h.addStretch(1)
            box = QWidget()
            box.setLayout(h)
            return box, sl, lab

        row = QHBoxLayout()
        self.audio_path = QLineEdit()
        self.audio_path.setPlaceholderText(_tr("no music"))
        self.audio_path.textEdited.connect(lambda t: self._audio_set("path", t.strip()))
        pick = QPushButton(_tr("Choose…"))
        pick.clicked.connect(self._pick_audio)
        clear = QPushButton(_tr("Clear"))
        clear.clicked.connect(lambda: (self.audio_path.setText(""), self._audio_set("path", "")))
        row.addWidget(self.audio_path, 1)
        row.addWidget(pick)
        row.addWidget(clear)
        holder = QWidget()
        holder.setLayout(row)
        f.addRow(_tr("Music track"), holder)

        box1, self.sl_clips, self.lab_clips = slider(
            0.0, 2.0, _tr("Every clip's own sound. Each clip can still be set individually in the\n"
                      "Clips && stages tab; this scales all of them together."))
        self.sl_clips.valueChanged.connect(lambda v: self._audio_set("clips", v / 100.0))
        f.addRow(_tr("Clip sound"), box1)

        box2, self.sl_music, self.lab_music = slider(
            0.0, 1.0, _tr("How loud the music sits under the clips."))
        self.sl_music.valueChanged.connect(lambda v: self._audio_set("gain", v / 100.0))
        f.addRow(_tr("Music"), box2)

        box3, self.sl_master, self.lab_master = slider(
            0.0, 2.0, _tr("The level of the finished film. Applied last, to everything together."))
        self.sl_master.valueChanged.connect(lambda v: self._audio_set("master", v / 100.0))
        f.addRow(_tr("Output"), box3)

        fades = QHBoxLayout()
        self.audio_duck = QCheckBox(_tr("Duck the music under the clips"))
        self.audio_duck.setToolTip(_tr("Keeps gunfire and the RO audible over the track."))
        self.audio_duck.toggled.connect(lambda v: self._audio_set("duck", bool(v)))
        self.audio_in = QDoubleSpinBox()
        self.audio_out = QDoubleSpinBox()
        for sp, attr in ((self.audio_in, "fade_in"), (self.audio_out, "fade_out")):
            sp.setRange(0.0, 20.0)
            sp.setSuffix(" s")
            sp.setMaximumWidth(76)
            sp.valueChanged.connect(lambda v, _a=attr: self._audio_set(_a, float(v)))
        self.audio_loop = QCheckBox(_tr("Repeat to fill the film"))
        self.audio_loop.setToolTip(_tr("Plays the kept part over and over until the film ends."))
        self.audio_loop.toggled.connect(lambda v: self._audio_set("loop", bool(v)))
        fades.addWidget(self.audio_duck)
        fades.addWidget(self.audio_loop)
        fades.addWidget(QLabel(_tr("   Music fade in")))
        fades.addWidget(self.audio_in)
        fades.addWidget(QLabel(_tr("out")))
        fades.addWidget(self.audio_out)
        fades.addStretch(1)
        fh = QWidget()
        fh.setLayout(fades)
        f.addRow("", fh)

        place = QHBoxLayout()
        self.audio_where = QLabel("")
        self.audio_where.setStyleSheet("color:#9ab")
        reset = QPushButton(_tr("Reset the music"))
        reset.setToolTip(_tr("Puts the track back at the start of the film with both edges undone."))
        reset.clicked.connect(self._reset_music)
        place.addWidget(self.audio_where, 1)
        place.addWidget(reset)
        ph = QWidget()
        ph.setLayout(place)
        f.addRow(_tr("Placing"), ph)

        self.clip_levels = QLabel("")
        self.clip_levels.setWordWrap(True)
        self.clip_levels.setStyleSheet("color:#9ab")
        f.addRow(_tr("Each clip"), self.clip_levels)
        return w

    def _intro_set(self, attr, value):
        if self._loading or getattr(self.m.intro, attr) == value:
            return
        self.begin_edit(N_("title card"))
        setattr(self.m.intro, attr, value)
        self.commit_edit()
        self._refresh()
        if self.m.intro.enabled and self.timeline.tl:
            self.timeline.playhead = min(self.timeline.playhead, max(0.0, self.m.intro.seconds - 0.05))
            self._scrubbed(self.timeline.playhead)

    def _audio_set(self, attr, value):
        if self._loading or getattr(self.m.audio, attr) == value:
            return
        self.begin_edit("music")
        setattr(self.m.audio, attr, value)
        self.commit_edit()

    def _pick_image(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Title card picture"), self.m.base_dir or "",
                                           _tr("Pictures (*.png *.jpg *.jpeg *.webp);;All files (*)"))
        if not f:
            return
        self.intro_img.setText(f)
        self._intro_set("image", f)
        self._fit_cover(f)

    def _fit_cover(self, path: str, force: bool = False):
        """Ask how a picture that is not the frame's shape should meet it.

        Only when it does not fit: a picture already the right shape has nothing to decide,
        and a dialog for it would be in the way. Pressing Cancel leaves whatever was set
        before, so this can be dismissed without changing anything. `force` is the "Fit…"
        button, which opens it on demand however well the picture fits.
        """
        from ..match_export import spec_for
        from .cover_dialog import CoverFitDialog, misfits
        if not path or not os.path.exists(path):
            return
        w, h, _fps = spec_for(self.m)
        if not force and not misfits(path, w, h):
            return
        i = self.m.intro
        dlg = CoverFitDialog(path, getattr(i, "image_fit", "cover"), float(getattr(i, "image_scale", 1.0)),
                             float(getattr(i, "image_x", 0.5)), float(getattr(i, "image_y", 0.5)), self)
        if dlg.exec() != QDialog.Accepted:
            return
        fit, scale, ax, ay = dlg.values()
        self._intro_set("image_fit", fit)
        self._intro_set("image_scale", scale)
        self._intro_set("image_x", ax)
        self._intro_set("image_y", ay)
        self._refresh()

    def _add_logos(self):
        """Several at once: a sponsor row is rarely one picture."""
        files, _ = QFileDialog.getOpenFileNames(self, _tr("Sponsor logos"), self.m.base_dir or "",
                                                _tr("Pictures (*.png *.jpg *.jpeg *.webp);;All files (*)"))
        if not files:
            return
        self.begin_edit(N_("add sponsors"))
        self.m.intro.logos = list(self.m.intro.logos) + [f for f in files if f]
        self.commit_edit()
        self._fill_logos()
        self._refresh_card()

    def _remove_logo(self):
        r = self.logo_list.currentRow()
        if r < 0 or r >= len(self.m.intro.logos):
            return
        self.begin_edit(N_("remove a sponsor"))
        logos = list(self.m.intro.logos)
        logos.pop(r)
        self.m.intro.logos = logos
        self.commit_edit()
        self._fill_logos()
        self.logo_list.setCurrentRow(min(r, len(logos) - 1))
        self._refresh_card()

    def _move_logo(self, step: int):
        r = self.logo_list.currentRow()
        logos = list(self.m.intro.logos)
        n = r + step
        if r < 0 or n < 0 or n >= len(logos):
            return
        self.begin_edit(N_("reorder the sponsors"))
        logos[r], logos[n] = logos[n], logos[r]
        self.m.intro.logos = logos
        self.commit_edit()
        self._fill_logos()
        self.logo_list.setCurrentRow(n)
        self._refresh_card()

    def _fill_logos(self):
        """The list, with anything that has gone missing called out rather than dropped."""
        self.logo_list.clear()
        for q in self.m.intro.logos:
            name = os.path.basename(q)
            self.logo_list.addItem(name if os.path.exists(q) else _tr("{0}  (missing)", name))

    def _refresh_card(self):
        self.timeline.update()
        self._scrubbed(self.timeline.playhead)

    def _pick_audio(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Music"), self.m.base_dir or "",
                                           _tr("Audio (*.mp3 *.m4a *.aac *.wav *.flac *.ogg);;All files (*)"))
        if f:
            self.audio_path.setText(f)
            self._warm_file(f)          # read its shape now, so the lane draws straight away
            self._audio_set("path", f)

    # ----------------------------------------------------------- timeline
    def _scrubbed(self, t: float):
        """Show the film at the playhead. Rendered small, so dragging stays responsive."""
        tl = self.timeline.tl
        if tl is None or not tl.slots:
            return
        slot, off = tl.at(t)
        mm, ss = divmod(t, 60)
        self.at.setText(_tr("{0}:{1:05.2f} of {2:.1f} s", int(mm), ss, tl.total)
                        + (_tr("  ·  {0}  ({1:.2f} s in)", slot.label, off) if slot else ""))
        if self._pv is None:
            self._pv = Preview(self.m, height=240)
        frame = self._pv.frame(tl, t)
        if frame is None:
            self.preview.setText(_tr("No picture here — the file may be missing"))
            return
        h, w = frame.shape[:2]
        img = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888).copy()
        self.preview.setPixmap(QPixmap.fromImage(img).scaled(
            self.preview.width(), self.preview.height(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ----------------------------------------------------------- playback
    def toggle_play(self):
        if self._playing:
            self.stop_play()
            return
        tl = self.timeline.tl
        if tl is None or not tl.slots:
            return
        if self.timeline.playhead >= tl.total - 0.05:
            self.timeline.playhead = 0.0
        if self.play_sound.isChecked():
            self._start_sound()
        self._playing = True
        self._play_from = self.timeline.playhead
        self._play_clock.restart()       # after the mix, so the clock is not already behind
        self.play_btn.setText(_tr("❚❚  Pause"))
        self._play_timer.start(33)

    def stop_play(self):
        self._playing = False
        self._play_timer.stop()
        self._player.stop()
        self.play_btn.setText(_tr("▶  Play"))

    def _user_scrubbed(self, _t: float):
        """Dragging the playhead by hand stops playback.

        Only a real drag reaches here --- the tick calls _scrubbed directly --- and without
        this the tick and the drag would fight over the playhead on every frame, and the
        sound would have to be restarted on every mouse move.
        """
        if self._playing:
            self.stop_play()

    def _sound_toggled(self, on: bool):
        if not on:
            self._player.stop()
        elif self._playing:
            self._start_sound()          # catch up from wherever the picture has got to

    def _warm_later(self):
        """Something changed: get ready for it, in a moment, in the background.

        Debounced rather than immediate because a drag along the timeline is dozens of
        changes a second, and each one would otherwise start a fresh decode of the film.
        """
        if self.m is not None:
            self._warm_timer.start()

    def _warm_up(self):
        """Decode the film's sound ahead of time, off the UI thread.

        Pressing play used to be where the waiting happened - the whole mix was built then,
        which is seconds on a long match with the window frozen behind a dialog. Doing it as
        soon as a clip or a track is added means play is instant, and nothing here touches
        the UI: the Qt-dependent part is worked out first, on this thread, and handed over.
        """
        tl = getattr(self.timeline, "tl", None)
        if self.m is None or tl is None or not tl.slots:
            return
        if self._warm is not None and self._warm.isRunning():
            return                        # one at a time; the next change will start another
        sig = audio_track.signature(self.m, tl)
        if sig == self._mix_sig or sig == self._warm_sig:
            return                        # already have it, or already getting it
        try:
            spans = audio_track.spans_for(self.m, tl)     # Qt's part, on Qt's thread
        except Exception:
            applog.quiet("the sound of the match couldn't be got ready")
            return
        m, self._warm_sig = self.m, sig

        def job(_prog, _cancelled):
            return sig, audio_track.build(m, tl, spans=spans)

        def got(res):
            got_sig, buf = res
            self._warm, self._warm_sig = None, None
            tl_now = getattr(self.timeline, "tl", None)
            if self.m is None or tl_now is None:
                return
            # The film may have been edited again while this was decoding; a mix of the
            # film as it was then is worse than none, so it is dropped.
            if got_sig == audio_track.signature(self.m, tl_now):
                self._mix, self._mix_sig = buf, got_sig

        def failed(_msg):
            self._warm, self._warm_sig = None, None

        from .main_window import Worker      # imported late: main_window loads this module
        self._warm = Worker(job, self)
        self._warm.done.connect(got)
        self._warm.failed.connect(failed)
        self._warm.start()

    def _mix_ready(self) -> bool:
        """Mix the film's sound, unless the last mix still matches.

        This costs a few seconds on a long match, so it happens on demand rather than on
        every edit, and only the settings that change the sound invalidate it.
        """
        tl = self.timeline.tl
        if tl is None or not tl.slots:
            return False
        sig = audio_track.signature(self.m, tl)
        if self._mix is not None and sig == self._mix_sig:
            return True
        was = self.play_btn.text()
        self.play_btn.setText(_tr("Preparing sound…"))
        self.play_btn.setEnabled(False)
        QApplication.processEvents()         # paint the label before the work starts
        try:
            self._mix = audio_track.build(self.m, tl)
            self._mix_sig = sig
        except Exception as exc:
            applog.quiet("the sound of the match couldn't be got ready")
            self._mix, self._mix_sig = None, None
            self.at.setText(_tr("Could not prepare the sound: {0}", exc))
            return False
        finally:
            self.play_btn.setText(was)
            self.play_btn.setEnabled(True)
        return self._mix is not None and len(self._mix) > 0

    def _start_sound(self):
        if not self._mix_ready():
            return
        if not self._player.start(self._mix, self.timeline.playhead) and self._player.problem:
            self.at.setText(self._player.problem)
            self.play_sound.setChecked(False)   # do not ask again every time play is pressed

    def _play_tick(self):
        """Advance by real time and draw whatever frame we can reach - frames are dropped, not queued."""
        tl = self.timeline.tl
        if tl is None or not self._playing:
            self.stop_play()
            return
        # The sound is not audible the instant the stream starts - the device buffers a
        # little first. The picture waits out exactly that much, or it leads the sound by
        # that gap for the whole film.
        lag = self._player.latency if self._player.playing else 0.0
        t = self._play_from + max(0.0, self._play_clock.elapsed() / 1000.0 - lag)
        if t >= tl.total:
            self.timeline.playhead = tl.total - 0.01
            self._scrubbed(self.timeline.playhead)
            self.timeline.update()
            self.stop_play()
            return
        self.timeline.playhead = t
        self._scrubbed(t)
        self.timeline.update()

    def _timeline_edit(self, what: str):
        """A trim, a reorder or a move of the music, recorded as one undo step.

        The state was taken when the drag started, by `starting`: taking it here would be
        too late, since the entry has already been changed and there would be nothing to
        compare against. begin_edit is still called in case the edit came from elsewhere;
        it does nothing when a step is already open.
        """
        self.begin_edit(what)
        self.commit_edit()
        self._refresh()

    def _row_chosen(self, r: int, *_):
        self.timeline.select(r)
        if not self._loading:
            self.part.load(self.m.entries[r] if 0 <= r < len(self.m.entries) else None)

    def part_changed(self, entry):
        """A transition, a card or a result screen was changed: show it, without building the whole list again."""
        t = self.timeline.playhead
        self._drop_preview()
        self.timeline.rebuild()
        self._warm_later()
        self.timeline.playhead = min(t, max(0.0, self.timeline.tl.total - 0.001)) if self.timeline.tl else 0.0
        self._scrubbed(self.timeline.playhead)

    def _picked(self, i: int):
        if 0 <= i < self.table.rowCount():
            self.table.selectRow(i)

    def _drop_preview(self):
        if self._pv is not None:
            self._pv.close()
            self._pv = None

    def _renamed(self, item: QTableWidgetItem):
        if self._loading or item.column() != 1:
            return
        e = self.m.entries[item.row()]
        if e.kind != KIND_CLIP:
            return
        self._set(e, "label", item.text().strip(), "rename")

    def _set(self, entry, attr, value, label):
        if self._loading or getattr(entry, attr) == value:
            return
        self.begin_edit(label)
        setattr(entry, attr, value)
        self.commit_edit()
        if attr in ("include", "label"):
            n = len(self.m.ordered())
            self.status.setText(_tr("{0} of {1} ticked for export", n, len(self.m.entries)))

    # ------------------------------------------------------------- the file
    def new_match(self):
        if not self.confirm_close():
            return
        self.m, self.path = Match(), ""
        self.history = hist.History()
        self.saver.set_path(None)
        self._refresh()

    # ------------------------------------------------------------- presets
    def _fill_presets(self, menu):
        menu.clear()
        menu.addAction(_tr("Save this match as a preset…"), self.save_preset)
        menu.addSeparator()
        got = match_preset.names()
        for text, slot in ((_tr("New match from"), self.new_from_preset), (_tr("Use on this match"), self.use_preset),
                           (_tr("Delete"), self.delete_preset)):
            sub = menu.addMenu(text)
            sub.setEnabled(bool(got))
            for name in got:
                sub.addAction(name.replace("&", "&&"), lambda n=name, s=slot: s(n))

    def save_preset(self):
        dlg = PresetDialog(self.m, self)
        if dlg.exec() != QDialog.Accepted:
            return
        name = dlg.name.text().strip()
        if match_preset.file_for(name).exists() and QMessageBox.question(
                self, _tr("Save as preset"), _tr("Replace the preset “{0}”?", name)) != QMessageBox.Yes:
            return
        try:
            match_preset.save(name, self.m, dlg.chosen(), dlg.music.isChecked())
        except OSError as e:
            applog.quiet("a match preset couldn't be saved", major=True)
            QMessageBox.critical(self, _tr("Save as preset"), _tr("Couldn't write the file:\n{0}", e))
            return
        self.status.setText(_tr("Saved the preset “{0}”. Presets ▸ New match from uses it.", name))

    def _preset(self, name):
        try:
            return match_preset.load(name)
        except Exception as e:  # noqa: BLE001
            applog.quiet("a match preset couldn't be read", major=True)
            QMessageBox.critical(self, _tr("Presets"), _tr("Couldn't read the preset:\n{0}", e))
            return None

    def new_from_preset(self, name):
        d = self._preset(name)
        if d is None or not self.confirm_close():
            return
        self.m, self.path = Match(), ""
        self.history = hist.History()
        self.saver.set_path(None)
        match_preset.apply(d, self.m)
        self._refresh()
        self.status.setText(_tr("Made from “{0}”. Fill in the match and add its stages.", name))

    def use_preset(self, name):
        d = self._preset(name)
        if d is None:
            return
        self.begin_edit(N_("preset"))
        match_preset.apply(d, self.m)
        self.commit_edit()
        self._refresh()
        self.status.setText(_tr("“{0}” is used. Undo brings back what it was.", name))

    def delete_preset(self, name):
        if QMessageBox.question(self, _tr("Presets"), _tr("Delete the preset “{0}”? Matches made with it aren't changed.",
                                                          name)) == QMessageBox.Yes:
            match_preset.delete(name)

    def open_match(self):
        if not self.confirm_close():
            return
        f, _ = QFileDialog.getOpenFileName(self, _tr("Open match"), "", MATCH_FILTER)
        if not f:
            return
        self.load(f)

    def load(self, path: str):
        self.m = Match.load(path)
        self.path = path
        self.history = hist.History.from_blob(self.m.history)
        self.saver.key = default_name(path)
        self.saver.set_path(path)
        self.saver.clean()
        self._refresh()

    def save(self, as_new: bool = False) -> bool:
        if as_new or not self.path:
            start = self.path or (self.m.name or "match") + SUFFIX
            f, _ = QFileDialog.getSaveFileName(self, _tr("Save match"), start, MATCH_FILTER)
            if not f:
                return False
            if not f.endswith(".json"):
                f += SUFFIX
            self.path = f
        self.commit_edit()
        self.history.mark_saved()
        self.m.history = self.history.to_blob()
        self.m.save(self.path)
        self.saver.key = default_name(self.path)
        self.saver.set_path(self.path)
        self.saver.clean()
        self.status.setText(_tr("Saved {0}", os.path.basename(self.path)))
        self._refresh()
        return True

    def _editor(self):
        """The analysis window this match was opened from, if it is still around."""
        p = self.parent()
        return p if hasattr(p, "unsaved_reason") else None

    def confirm_close(self) -> bool:
        """Ask once about the match and about whatever stage is open, rather than twice over."""
        ed = self._editor()
        stage_why = ed.unsaved_reason() if ed is not None else ""
        match_dirty = (self.m.entries or self.m.name) and (not self.path or self.saver.dirty)
        if not match_dirty and not stage_why:
            return True
        bits = []
        if match_dirty:
            bits.append(_tr("“{0}” has changes that are not saved.", self.m.name or _tr('This match')))
        if stage_why:
            name = (ed.project.stage_name or _tr("the open stage")) if ed.project else _tr("the open stage")
            bits.append(_tr("“{0}” is open in the analysis window. {1}", name, stage_why))
        box = QMessageBox(self)
        box.setWindowTitle(_tr("Save before closing?"))
        box.setIcon(QMessageBox.Warning)
        box.setText(bits[0])
        box.setInformativeText(("\n\n".join(bits[1:]) + _tr("\n\nSave will save both.")) if len(bits) > 1
                               else _tr("Analysing takes a while - saving is cheap."))
        box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Save)
        c = box.exec()
        if c == QMessageBox.Cancel:
            return False
        if c != QMessageBox.Save:
            return True
        if stage_why and ed is not None:
            ed.save_project()
            if ed.unsaved_reason():          # they backed out of the stage's file dialog
                return False
        return self.save() if match_dirty else True

    def closeEvent(self, e):
        self.stop_play()
        self._warm_timer.stop()
        self._drop_preview()
        if not self.confirm_close():
            e.ignore()
            return
        # Let the background decode finish before the window goes: it holds references to
        # things that are about to be torn down, and a thread outliving them crashes.
        w, self._warm = self._warm, None
        if w is not None and w.isRunning():
            w.cancelled = True
            w.wait(4000)
        self.saver.save_now("force")
        super().closeEvent(e)

    # ------------------------------------------------------------- export
    def export(self):
        if not self.m.ordered():
            QMessageBox.information(self, _tr("Nothing to export"),
                                    _tr("Tick at least one stage or clip first."))
            return
        dlg = MatchExportDialog(self.m, self.timeline.tl.total if self.timeline.tl else 0.0, self)
        if dlg.exec() != QDialog.Accepted:
            return
        self.begin_edit(N_("export settings"))
        dlg.apply()
        self.commit_edit()
        base = (self.m.name or default_name(self.path) or "match").replace(" ", "_")
        out, _ = QFileDialog.getSaveFileName(self, _tr("Export match"), f"{base}.mp4",
                                             _tr("Video (*.mp4);;All files (*)"))
        if not out:
            return
        from .main_window import Worker          # imported late: main_window loads this module
        prog = QProgressDialog(_tr("Starting…"), _tr("Cancel"), 0, 1000, self)
        prog.setWindowTitle(_tr("Exporting the match"))
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setValue(0)
        prog.show()
        QApplication.processEvents()             # paint it before the work starts

        from ..match_export import export_match
        worker = Worker(lambda progress, cancel: export_match(self.m, out, progress, cancel), self)
        self._export_worker = worker
        prog.canceled.connect(lambda: setattr(worker, "cancelled", True))
        worker.progress.connect(lambda v, msg: (prog.setValue(int(v * 1000)),
                                                prog.setLabelText(msg or _tr("Exporting…"))))

        def finished(path):
            prog.close()
            applog.did("match exported", file=os.path.basename(path), stages=len(self.m.entries) if hasattr(self.m, "entries") else "?")
            self.status.setText(_tr("Exported {0}", os.path.basename(path)))
            QMessageBox.information(self, _tr("Export finished"), _tr("Saved:\n{0}", path))

        def failed(msg):
            prog.close()
            if "cancel" in msg.lower():
                self.status.setText(_tr("Export cancelled. Nothing was written."))
                return
            QMessageBox.warning(self, _tr("Export stopped"), msg[:3000])

        worker.done.connect(finished)
        worker.failed.connect(failed)
        worker.start()
