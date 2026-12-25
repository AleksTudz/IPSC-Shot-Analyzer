"""Main application window."""
from __future__ import annotations

import copy
import json
import os
import time
import traceback

import numpy as np

from PySide6.QtCore import QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMessageBox,
                               QProgressDialog, QPushButton, QSlider, QSpinBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from .. import (applog, autofind, autosave, box_track, detect, faultlines, follow, history as hist, learn, media,
                people, register, scoring, topdown_track, track_memory)
from .. import settings as app_settings
from .. import export as export_mod
from ..export import export_video
from ..media import FrameReader, FrameStream, envelope_ms, is_file, load_audio, load_playback_audio, probe
from ..models import CAMERA_HUD, CAMERA_TOPDOWN, MODE_HUD, MODE_SBS, Project, camera_of
from ..overlay import Composer, compose_edit_view
from .audio import AudioPlayback
from .grabber import FrameGrabber
from .score_panel import ScorePanel
from .seekbar import SeekBar
from .setup_dialog import SetupDialog
from .speed import SpeedControl
from .timeline import Timeline
from .video_view import VideoView


PREVIEW_W = 1280
REJECT_LABEL = {"quiet": "✕ too quiet", "recoil": "✕ no recoil", "ai": "✕ AI: not a shot",
                "count": "✕ quieter bang", "review": "✕ you: not a shot", "echo": "✕ echo"}


class Worker(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.cancelled = False

    def run(self):
        def prog(v, m=""):
            try:
                self.progress.emit(v, m)
            except RuntimeError:          # window already closed
                self.cancelled = True
        try:
            res = self.fn(prog, lambda: self.cancelled)
        except Exception as e:  # noqa: BLE001
            try:
                self.failed.emit(f"{e}\n\n{traceback.format_exc()}")
            except RuntimeError:          # window already closed: nobody to tell
                pass
            return
        try:
            self.done.emit(res)
        except RuntimeError:              # window already closed: nobody to tell
            pass


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # The version is in the title because the first question about any odd behaviour is
        # which build it is, and a window title is the one place nobody has to go looking.
        self.setWindowTitle(f"IPSC Shot Analyzer {__version__}")
        self._init_autosave()
        self.resize(1500, 920)
        self.project: Project | None = None
        self.project_path: str | None = None
        self.audio, self.env, self.bangs = {}, {}, {}
        self._loop = None            # (end, return-to) while replaying around a shot
        self._learn_pending = set()  # tracks corrected by hand, waiting to be learned
        self._learn_worker = None
        self._learn_timer = QTimer(self)
        self._learn_timer.setSingleShot(True)
        self._learn_timer.setInterval(3000)
        self._learn_timer.timeout.connect(self._learn_now)
        self.infos, self.readers = [], []
        self.composer: Composer | None = None
        self.view = ("edit", 0)
        self.pos = 0.0
        self.playing = False
        self.selected = -1
        self.history = hist.History()
        self._pending = None
        self.workers = []
        self.sound = AudioPlayback(self)
        self.grabber = FrameGrabber(self)
        self.grabber.ready.connect(self._frame_ready)
        self._shown = {}             # track -> (time, width, frame) last frame we have
        self._paused = None          # (view, pos) where the playback decoders are parked
        self._stream_widths = None
        self.streams = None          # background decoders while playing

        try:
            self.brain = learn.Brain()
        except Exception:  # noqa: BLE001 – never let learning break the app
            self.brain = None
        self._build_ui()
        self._build_menu()
        self.timer = QTimer(self)
        self.timer.setInterval(15)
        self.timer.timeout.connect(self._tick)
        self._apply_settings()
        self._update_enabled()
        # once the window is up: mention anything left unsaved by a previous run, without a modal
        QTimer.singleShot(600, self.note_recovery)

    # ================================================================== UI
    def _build_ui(self):
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6)
        self.video = VideoView()
        self.video.roiSelected.connect(self._roi_selected)
        self.video.areaDrawn.connect(self._area_drawn)
        self.video.pathDrawn.connect(self._path_drawn)
        lv.addWidget(self.video, 1)
        self.seekbar = SeekBar()
        self.seekbar.setToolTip("Click or drag to move through the whole video. Shaded = what the timeline shows.")
        self.seekbar.seekRequested.connect(self._seekbar_seek)
        self.seekbar.dragStarted.connect(self._seekbar_grab)
        self.seekbar.dragFinished.connect(self._seekbar_release)
        self._seek_row = QHBoxLayout()
        self._seek_row.addWidget(self.seekbar, 1)
        lv.addLayout(self._seek_row)

        tr = QHBoxLayout()
        self.view_box = QComboBox()
        self.view_box.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.view_box.currentIndexChanged.connect(self._view_changed)
        self.btn_play = QPushButton("▶ Play")
        self.btn_play.clicked.connect(self.toggle_play)
        b_beep = QPushButton("⇤ Beep")
        b_beep.setToolTip("Jump to 1 s before the start beep")
        b_beep.clicked.connect(self.goto_beep)
        b_prev = QPushButton("◀ frame")
        b_prev.clicked.connect(lambda: self.step(-1))
        b_next = QPushButton("frame ▶")
        b_next.clicked.connect(lambda: self.step(1))
        b_pbang = QPushButton("◀ bang")
        b_pbang.setToolTip("Previous bang in the sound [,]")
        b_pbang.clicked.connect(lambda: self.goto_bang(-1))
        b_nbang = QPushButton("bang ▶")
        b_nbang.setToolTip("Next bang in the sound [.]")
        b_nbang.clicked.connect(lambda: self.goto_bang(1))
        b_around = QPushButton("⟲ Replay")
        b_around.setToolTip("Play 0.5 s before to 0.5 s after the selected shot (or the playhead), "
                            "then come back [P]")
        b_around.clicked.connect(self.play_around)
        self.speed_ctl = SpeedControl()
        self.speed_ctl.speedChanged.connect(self._speed_changed)
        self.speed = 1.0
        self.time_lbl = QLabel("–")
        self.time_lbl.setMinimumWidth(200)
        for w in (self.view_box, self.btn_play, b_beep, b_prev, b_next, b_pbang, b_nbang, b_around):
            tr.addWidget(w)
        tr.addWidget(self.time_lbl, 1)
        self._seek_row.addWidget(self.speed_ctl)
        lv.addLayout(tr)

        self.pick_banner = QLabel("")
        self.pick_banner.setWordWrap(True)
        self.pick_banner.setStyleSheet("background:#5a4a1c; color:#ffe9b0; padding:6px; border-radius:4px;"
                                       "font-weight:bold")
        self.pick_banner.hide()
        lv.addWidget(self.pick_banner)
        self._pick_last = None       # the time you entered while waiting for you to mark the last shot

        self.timeline = Timeline()
        self.timeline.seekRequested.connect(self._timeline_seek)
        self.timeline.shotSelected.connect(self._select_shot)
        self.timeline.shotMoved.connect(self._shot_moved)
        self.timeline.beepMoved.connect(lambda t: self._edit(lambda tr: setattr(tr, "beep_time", t)))
        self.timeline.stopMoved.connect(lambda t: self._edit(lambda tr: setattr(tr, "stop_time", t)))
        self.timeline.addShotRequested.connect(self.add_shot_at)
        self.timeline.restoreRequested.connect(self.restore_rejected)
        lv.addWidget(self.timeline)
        hint = QLabel("Timeline: click = seek · drag markers to adjust · double-click = add shot · "
                      "wheel = zoom · right-drag = pan")
        hint.setStyleSheet("color:#8a8f9c")
        lv.addWidget(hint)
        split.addWidget(left)

        right = QWidget()
        right.setMinimumWidth(380)
        rv = QVBoxLayout(right)

        st = app_settings.get()
        g = QGroupBox("Detection")
        f = QFormLayout(g)
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(0, 100)
        self.sens.setValue(st.sensitivity)
        self.sens.setToolTip("Higher finds quieter bangs (and more noise). Default in Settings ▸ Detection.")
        f.addRow("Sensitivity", self.sens)
        self.min_split = QSpinBox()
        self.min_split.setRange(60, 500)
        self.min_split.setValue(st.min_split_ms)
        self.min_split.setToolTip("Bangs closer together than this are one shot plus its echo (or a second noise\n"
                                  "from the same shot): the loudest is kept. 100 ms suits nearly\n"
                                  "everyone; lower it only for very fast Open/PCC shooters.")
        self.min_split.setSuffix(" ms")
        f.addRow("Shortest split", self.min_split)
        row = QHBoxLayout()
        self.btn_analyze = QPushButton("Find beep + shots")
        self.btn_analyze.clicked.connect(lambda: self.analyze(keep_beep=False))
        self.btn_redetect = QPushButton("Re-detect shots")
        self.btn_redetect.setToolTip("Keep the current beep / cut-off and detect shots again")
        self.btn_redetect.clicked.connect(lambda: self.analyze(keep_beep=True))
        row.addWidget(self.btn_analyze)
        row.addWidget(self.btn_redetect)
        f.addRow(row)
        self.ai_status = QLabel("")          # one line: which options are on (AI, recoil check…)
        self.ai_status.setWordWrap(True)
        self.ai_status.setStyleSheet("color:#9fb4c8")
        self.ai_status.linkActivated.connect(lambda _: self.open_settings("Detection"))
        f.addRow(self.ai_status)
        rv.addWidget(g)

        g = QGroupBox("Shots")
        v = QVBoxLayout(g)
        self.summary = QLabel("–")
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["#", "Time", "Split", "Visual"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.cellClicked.connect(self._table_clicked)
        v.addWidget(self.table, 1)

        def btn(text, slot, tip=""):
            b = QPushButton(text)
            b.clicked.connect(slot)
            if tip:
                b.setToolTip(tip)
            return b
        grid = QHBoxLayout()
        grid.addWidget(btn("Beep here [B]", self.set_beep_here))
        grid.addWidget(btn("Add shot [S]", lambda: self.add_shot_at(self._active_src_time())))
        grid.addWidget(btn("Delete [Del]", self.delete_shot))
        grid.addWidget(btn("Clear all", self.clear_all_shots, "Remove every shot for this shooter (Ctrl+Z to undo)"))
        grid.addWidget(btn("Review bangs… [R]", self.review_bangs,
                           "Step through every bang with a zoomed view of the gun: S = shot, N = not a shot"))
        v.addLayout(grid)
        grid = QHBoxLayout()
        grid.addWidget(btn("Last shot here [L]", self.set_stop_here,
                           "Everything after the playhead is ignored"))
        grid.addWidget(btn("Stop at selected", self.stop_at_selected))
        grid.addWidget(btn("Clear cut-off", lambda: self._edit(lambda t: setattr(t, "stop_time", None))))
        grid.addWidget(btn("Correct time… [T]", self.correct_time,
                           "Enter the right time (e.g. from your shot timer). The app finds your last shot and "
                           "checks the beep against it."))
        v.addLayout(grid)
        grid = QHBoxLayout()
        grid.addWidget(btn("−10 ms", lambda: self.nudge(-0.010)))
        grid.addWidget(btn("−1 ms [Z]", lambda: self.nudge(-0.001)))
        grid.addWidget(btn("+1 ms [X]", lambda: self.nudge(0.001)))
        grid.addWidget(btn("+10 ms", lambda: self.nudge(0.010)))
        grid.addWidget(btn("Snap [N]", self.snap_selected, "Move the selected shot onto the nearest sound onset"))
        v.addLayout(grid)
        rv.addWidget(g, 1)

        self.gun_group = QGroupBox("Gun area (HUD)")
        v = QVBoxLayout(self.gun_group)
        lbl = QLabel("Recoil is measured in the lower middle of the picture by default. If your gun sits "
                     "elsewhere (chest cam, left/right offset), pause on a frame and draw a box around "
                     "the gun and hands.")
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        row = QHBoxLayout()
        row.addWidget(btn("Draw gun area", self.start_gun_box))
        row.addWidget(btn("Reset to default", self.reset_gun_area))
        v.addLayout(row)
        rv.addWidget(self.gun_group)

        self._runners_up, self._guessed_start = {}, {}      # per video, for "Wrong person"
        self.move_group = QGroupBox("Movement trace (top-down)")
        v = QVBoxLayout(self.move_group)
        lbl = QLabel("The app looks through the whole clip and follows the fastest-moving person, who is "
                     "nearly always the shooter. If it picks someone else, pause where the shooter is in "
                     "plain view, press 'Draw box && track' and drag a box around them. A box drawn "
                     "where the line is broken fills in the gap.")
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        row = QHBoxLayout()
        row.addWidget(btn("Find shooter automatically", self.find_shooter,
                          "Looks through the whole clip for the fastest-moving person and follows them"), 2)
        self.btn_next = btn("Wrong person – try next", self.next_person,
                            "Follows the next fastest person instead")
        self.btn_next.setEnabled(False)
        row.addWidget(self.btn_next, 1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(btn("Draw box && track", self.start_box))
        row.addWidget(btn("Clear trace", lambda: self._edit(lambda t: t.clear_trace())))
        v.addLayout(row)
        self.chk_major = QCheckBox("Major movements only")
        self.chk_major.setToolTip("Shows where the shooter stopped and the way between the stops. "
                                  "Untick to see every small movement.")
        self.chk_major.clicked.connect(self._major_toggled)
        v.addWidget(self.chk_major)
        row = QHBoxLayout()
        row.addWidget(btn("Draw shooting area", self.start_area,
                          "Click round the inside of the fault lines. A competitor is always "
                          "inside them, so nothing outside can be mistaken for the shooter. "
                          "Drawn once per stage; draw again to add another area."))
        row.addWidget(btn("Draw path", self.start_path,
                          "Click along the line the shooter walks inside the fault lines. "
                          "Tighter again than the area, and given a sensible width."))
        row.addWidget(btn("Find fault lines", self.detect_area,
                          "Fault lines are red on every stage, so they can usually be found. "
                          "Check what it suggests and redraw it if it has got it wrong."))
        row.addWidget(btn("Clear limits", self.clear_area, "Remove every drawn area and path"))
        v.addLayout(row)
        rv.addWidget(self.move_group)

        self.score_panel = ScorePanel()
        self.score_panel.changed.connect(self._score_edited)
        self.score_panel.editAll.connect(self.edit_info)
        rv.addWidget(self.score_panel)

        row = QHBoxLayout()
        self.btn_overlay = QPushButton("Overlay…")
        self.btn_overlay.setToolTip("Customize this stage's overlay (Ctrl+K)")
        self.btn_overlay.setMinimumHeight(40)
        self.btn_overlay.clicked.connect(self.customize_overlay)
        self.btn_export = QPushButton("Export video…")
        self.btn_export.setMinimumHeight(40)
        self.btn_export.clicked.connect(self.export)
        row.addWidget(self.btn_overlay, 1)
        row.addWidget(self.btn_export, 2)
        rv.addLayout(row)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        self.setCentralWidget(split)

    def _build_menu(self):
        def act(menu, text, slot, key=None):
            a = QAction(text, self)
            if isinstance(key, (list, tuple)):
                a.setShortcuts([QKeySequence(k) for k in key])
                a.setShortcutContext(Qt.WindowShortcut)
            elif key:
                a.setShortcut(QKeySequence(key))
                a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(slot)
            menu.addAction(a)
            self.addAction(a)
            return a
        m = self.menuBar().addMenu("&File")
        act(m, "New stage…", self.new_stage, "Ctrl+N")
        act(m, "Open project…", self.open_project, "Ctrl+O")
        act(m, "Save project", self.save_project, "Ctrl+S")
        act(m, "Save project as…", lambda: self.save_project(as_new=True), "Ctrl+Shift+S")
        act(m, "Revert to opened version…", self.revert_to_opened)
        act(m, "Recover unsaved work…", self.offer_recovery)
        m.addSeparator()
        act(m, "Match…", self.open_match_window, "Ctrl+M")
        m.addSeparator()
        act(m, "Export video…", self.export, "Ctrl+E")
        m.addSeparator()
        act(m, "Settings…", self.open_settings, "Ctrl+,")
        m.addSeparator()
        act(m, "Quit", self.close, "Ctrl+Q")
        m = self.menuBar().addMenu("&Edit")
        act(m, "Shooter info & score…", self.edit_info, "Ctrl+I")
        act(m, "Customize overlay…", self.customize_overlay, "Ctrl+K")
        self.act_undo = act(m, "Undo", self.undo, "Ctrl+Z")
        self.act_redo = act(m, "Redo", self.redo, "Ctrl+Shift+Z")
        self.act_redo.setShortcuts(["Ctrl+Shift+Z", "Ctrl+Y"])
        m.addSeparator()
        act(m, "Set beep at playhead", self.set_beep_here, "B")
        act(m, "Add shot at playhead", lambda: self.add_shot_at(self._active_src_time()), "S")
        act(m, "Delete selected shot", self.delete_shot, "Delete")
        act(m, "Clear all shots", self.clear_all_shots, "Ctrl+Shift+Delete")
        act(m, "Review bangs…", self.review_bangs, "R")
        act(m, "Correct the time…", self.correct_time, "T")
        act(m, "Cancel marking", self._cancel_pick, "Esc")
        act(m, "Last shot cut-off at playhead", self.set_stop_here, "L")
        act(m, "Nudge selected −1 ms", lambda: self.nudge(-0.001), "Z")
        act(m, "Nudge selected +1 ms", lambda: self.nudge(0.001), "X")
        act(m, "Nudge selected −10 ms", lambda: self.nudge(-0.01), "Shift+Z")
        act(m, "Nudge selected +10 ms", lambda: self.nudge(0.01), "Shift+X")
        act(m, "Snap selected to sound onset", self.snap_selected, "N")
        act(m, "Select previous shot", lambda: self._select_rel(-1), "Up")
        act(m, "Select next shot", lambda: self._select_rel(1), "Down")
        m = self.menuBar().addMenu("&Playback")
        act(m, "Play / pause", self.toggle_play, "Space")
        act(m, "Previous frame", lambda: self.step(-1), "Left")
        act(m, "Next frame", lambda: self.step(1), "Right")
        act(m, "Back 0.5 s", lambda: self.seek(self.pos - 0.5), "Shift+Left")
        act(m, "Forward 0.5 s", lambda: self.seek(self.pos + 0.5), "Shift+Right")
        act(m, "Go to beep", self.goto_beep, "Home")
        m.addSeparator()
        act(m, "Next bang", lambda: self.goto_bang(1), ".")
        act(m, "Previous bang", lambda: self.goto_bang(-1), ",")
        act(m, "Replay around shot / playhead", self.play_around, "P")
        act(m, "Slower", lambda: self.change_speed(-1), ["-", "[", "Keypad+-"])
        act(m, "Faster", lambda: self.change_speed(1), ["+", "]", "Keypad++"])
        act(m, "Normal speed", lambda: self.speed_ctl.set_speed(1.0), ["0", "\\", "Keypad+0"])
        m = self.menuBar().addMenu("&Help")
        act(m, "Test sound…", lambda: self.open_settings("Sound"))
        act(m, "How to use", self.show_help)
        m.addSeparator()
        self.act_verbose = QAction("Verbose logging", self, checkable=True)
        self.act_verbose.setChecked(bool(app_settings.get().verbose_log))
        self.act_verbose.setToolTip("Write a running commentary to a log file, to send with a bug report.")
        self.act_verbose.toggled.connect(self.set_verbose_log)
        m.addAction(self.act_verbose)
        act(m, "Open log folder", self.open_log_folder)
        act(m, "Copy diagnostics", self.copy_diagnostics)
        m.addSeparator()
        act(m, f"About IPSC Shot Analyzer {__version__}", self.show_about)

    def _update_enabled(self):
        has = self.project is not None
        for w in (self.btn_analyze, self.btn_redetect, self.btn_export, self.btn_overlay, self.btn_play, self.table):
            w.setEnabled(has)
        cam = camera_of(self.project, self.active_track()) if (has and self.active_track()) else None
        self.move_group.setVisible(cam == "topdown")
        if cam == "topdown":
            self.chk_major.setChecked(bool(self.active_track().trace_major))
            self._show_next()
        # bring the stage's fault lines back on screen when a stage is opened or switched
        tr_ = self.active_track() if has else None
        self.video.set_area(faultlines.regions_of(getattr(tr_, "shoot_area", [])) if tr_ is not None else [])
        self.video.set_paths(faultlines.regions_of(getattr(tr_, "shoot_path", []), min_pts=2)
                             if tr_ is not None else [])
        hud = cam == CAMERA_HUD
        # the gun area only feeds the recoil check, which is off unless it's turned on in Settings
        self.gun_group.setVisible(hud and app_settings.get().recoil_check)
        self._update_ai_status()

    # ------------------------------------------------------------- logging
    def set_verbose_log(self, on: bool):
        st = app_settings.get()
        st.verbose_log = bool(on)
        st.save()                       # save() is a method on the settings, not on the module
        app_settings.set_current(st)
        applog.setup(bool(on))
        if on:
            applog.info("verbose logging switched on from the Help menu")
        self.statusBar().showMessage(          # there is no self.status; this threw every time
            f"Verbose logging {'on' if on else 'off'} — {applog.log_path()}", 8000)

    def open_log_folder(self):
        """Show the log in the file manager, so it can be attached to a mail."""
        p = applog.log_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.touch()
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def show_about(self):
        QMessageBox.about(self, "IPSC Shot Analyzer",
                          f"<h3>IPSC Shot Analyzer {__version__}</h3>"
                          f"<p>Shot timing, overlays and match films for practical shooting.</p>"
                          f"<p style='color:#9ab'>Alpha — expect rough edges, and please report them. "
                          f"Help ▸ Copy diagnostics puts everything useful on the clipboard.</p>")

    def copy_diagnostics(self):
        """Everything about this machine, on the clipboard, ready to paste into a report."""
        text = applog.environment()
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "Diagnostics copied",
                                "Paste this into your bug report:\n\n" + text)

    # ============================================================ project io
    def new_stage(self):
        dlg = SetupDialog(None, self)
        if dlg.exec():
            self.project_path = None
            self.load_project(dlg.project, analyze=True)

    def customize_overlay(self):
        if not self.project:
            return
        from .overlay_editor import OverlayEditor
        self.stop_play()
        tau = self.pos if self.view[0] == "final" else (
            self.pos - (self.project.tracks[self.active_index()].beep_time or 0))
        ed = OverlayEditor(self.project, self.readers, self.infos, tau if tau > 0 else 2.0, self)
        if ed.exec():
            self.begin_edit("overlay")
            self.project.theme = ed.pr.theme
            self.project.assets = ed.pr.assets
            for t, t2 in zip(self.project.tracks, ed.pr.tracks):
                t.shooter.logo_id, t.shooter.club_logo_id = t2.shooter.logo_id, t2.shooter.club_logo_id
                t.shooter.sponsor_ids = list(t2.shooter.sponsor_ids)
            self.composer = Composer(self.project, self.infos)
            self.render()

    def edit_info(self):
        if not self.project:
            return self.new_stage()
        old_paths = [t.video_path for t in self.project.tracks]
        old_mode = self.project.mode
        dlg = SetupDialog(self.project, self)
        if dlg.exec():
            new = dlg.project
            changed = [t.video_path for t in new.tracks] != old_paths or new.mode != old_mode
            self.load_project(new, analyze=changed)

    def open_project(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open project", "", "IPSC analysis (*.ipsc.json *.json)")
        if not f:
            return
        try:
            with open(f, "r", encoding="utf8") as fh:
                pr = Project.from_json(fh.read())
        except Exception as e:  # noqa: BLE001
            return QMessageBox.critical(self, "Open failed", str(e))
        n = 2 if pr.mode == MODE_SBS else 1
        for t in pr.tracks[:n]:
            if not is_file(t.video_path):
                QMessageBox.information(self, "Video moved", f"Cannot find {t.video_path}. Please locate it.")
                p, _ = QFileDialog.getOpenFileName(self, "Locate video", os.path.dirname(f))
                if not p:
                    return
                t.video_path = p
        self.project_path = f
        self.load_project(pr, analyze=False)

    # ---------------------------------------------------------- autosaving
    def _autosave_body(self) -> str:
        if not self.project:
            return ""
        self.project.history = self.history.to_blob()   # so a crash keeps the way back too
        return self.project.to_json()

    def _autosave_key(self) -> str:
        """Stable per stage, so a recovery copy is replaced rather than piling up."""
        if self.project_path:
            return os.path.splitext(os.path.basename(self.project_path))[0]
        pr = self.project
        if not pr:
            return "untitled"
        vid = pr.tracks[0].video_path if pr.tracks else ""
        return (pr.stage_name or os.path.splitext(os.path.basename(vid))[0] or "untitled")

    def _init_autosave(self):
        st = app_settings.get()
        self.saver = autosave.AutoSaver(self._autosave_body, interval=float(st.autosave_secs),
                                        enabled=bool(st.autosave))
        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(5000)          # the saver itself decides when it is really due
        self._auto_timer.timeout.connect(self._autosave_tick)
        self._auto_timer.start()

    def _autosave_tick(self):
        if self.saver.tick():
            self.statusBar().showMessage(self.saver.status(), 3000)

    def touch(self):
        """Something about the project changed. Cheap: it only sets a flag."""
        s = getattr(self, "saver", None)
        if s is not None:
            s.touch()

    def autosave_now(self, reason: str = ""):
        s = getattr(self, "saver", None)
        if s is None or not self.project:
            return
        s.key = self._autosave_key()
        s.name = self.project.stage_name or (self.project.tracks[0].shooter.name()
                                             if self.project.tracks else "")
        s.set_path(self.project_path)
        if s.dirty and s.save_now(reason):
            self.statusBar().showMessage(self.saver.status(), 3000)

    def revert_to_opened(self):
        s = getattr(self, "saver", None)
        bak = s.revert_path() if s else None
        if not bak:
            QMessageBox.information(self, "Nothing to revert to",
                                    "This stage hasn't been autosaved yet, so the file on disk is still "
                                    "the one you opened.")
            return
        if QMessageBox.question(self, "Revert to opened version",
                                "Throw away every change since you opened this stage, including the ones "
                                "autosave has already written?") != QMessageBox.Yes:
            return
        with open(bak, encoding="utf-8") as fh:
            text = fh.read()
        autosave.atomic_write(self.project_path, text)
        self.saver.clean()
        self.load_project(Project.from_json(text), analyze=False)
        self.statusBar().showMessage("Reverted to the version you opened.", 5000)

    def note_recovery(self):
        """Say that unsaved work is there, without a dialog in the way of starting work."""
        recs = autosave.list_recoveries()
        if not recs:
            return
        more = f" and {len(recs) - 1} more" if len(recs) > 1 else ""
        self.statusBar().showMessage(
            f"Unsaved work from a previous run: “{recs[0].name}”{more}. "
            f"File ▸ Recover unsaved work… to open it.", 15000)

    def offer_recovery(self):
        """File ▸ Recover unsaved work: whatever was never saved to a file of its own."""
        recs = autosave.list_recoveries()
        if not recs:
            QMessageBox.information(self, "Nothing to recover",
                                    "There is no unsaved work waiting. Everything has been saved to a file.")
            return
        r = recs[0]
        more = f" (and {len(recs) - 1} more)" if len(recs) > 1 else ""
        if QMessageBox.question(
                self, "Unsaved work found",
                f"“{r.name}” was never saved to a file.\nLast kept {r.age()}{more}.\n\nOpen it?") != QMessageBox.Yes:
            return
        try:
            pr = Project.from_json(r.text())
        except Exception as e:
            QMessageBox.warning(self, "Could not reopen", f"That recovery file could not be read: {e}")
            return
        self.project_path = ""
        self.load_project(pr, analyze=False)
        autosave.clear_recovery(r.path)
        self.statusBar().showMessage("Recovered. Save it somewhere to keep it.", 8000)

    def open_match_window(self):
        """The match window is its own thing; this is the only place the editor knows about it."""
        from .match_window import MatchWindow
        w = getattr(self, "_match_win", None)
        if w is None:
            w = MatchWindow(self, open_stage=self.open_stage_file)
            self._match_win = w
        w.show()
        w.raise_()
        w.activateWindow()

    def open_stage_file(self, path: str):
        """Open a stage the match window picked, in this editor."""
        try:
            with open(path, encoding="utf-8") as f:
                pr = Project.from_json(f.read())
        except Exception as e:
            QMessageBox.warning(self, "Could not open", f"{os.path.basename(path)}: {e}")
            return
        self.project_path = path
        self.load_project(pr, analyze=False)
        self.raise_()
        self.activateWindow()

    def save_project(self, as_new=False):
        if not self.project:
            return
        if as_new or not self.project_path:
            name = self.project.tracks[0].shooter.name().replace(".", "").replace(" ", "_") or "stage"
            f, _ = QFileDialog.getSaveFileName(self, "Save project", f"{name}.ipsc.json",
                                               "IPSC analysis (*.ipsc.json)")
            if not f:
                return
            self.project_path = f
        self.commit_edit()
        self.history.mark_saved()
        self.project.history = self.history.to_blob()
        autosave.atomic_write(self.project_path, self.project.to_json())
        s = getattr(self, "saver", None)
        if s is not None:
            s.key = self._autosave_key()
            s.set_path(self.project_path)
            s.clean()
        self.statusBar().showMessage(f"Saved {self.project_path}", 4000)

    def n_tracks(self):
        return 2 if self.project and self.project.mode == MODE_SBS else 1

    def load_project(self, pr: Project, analyze: bool):
        self.autosave_now("switching stage")    # never lose the one we are leaving
        self._learn_flush()                 # learn the previous stage's last corrections first
        self.stop_play()
        for r in self.readers:
            r.close()
        self.project = pr
        self.history = hist.History()
        n = self.n_tracks()
        self.stop_play()
        self._close_streams()
        self._shown = {}
        self.readers = [FrameReader(t.video_path) for t in pr.tracks[:n]]
        self.infos = [r.info for r in self.readers]
        for t, info in zip(pr.tracks, self.infos):
            t.show_trace(aspect=info.width / max(1, info.height))      # tidied as this version does it
        self.composer = Composer(pr, self.infos)
        self.view_box.blockSignals(True)
        self.view_box.clear()
        for i in range(n):
            self.view_box.addItem(f"Edit: {pr.tracks[i].shooter.name()}", ("edit", i))
        self.view_box.addItem("Final preview (as exported)", ("final",))
        self.view_box.blockSignals(False)
        self.view = ("edit", 0)
        self.pos = 0.0
        self._update_enabled()
        self.setWindowTitle(f"IPSC Shot Analyzer {__version__} – "
                            f"{pr.stage_name or pr.tracks[0].shooter.name()}")
        self.history = hist.History.from_blob(getattr(pr, "history", "") or "")
        self._pending = None
        self._update_history_actions()
        s = getattr(self, "saver", None)
        if s is not None:                   # the new stage starts clean, under its own name
            s.key = self._autosave_key()
            s.set_path(self.project_path)
            s.clean()
        self._ensure_alignment()

        paths = [t.video_path for t in pr.tracks[:n] if t.video_path not in self.audio]

        def job(progress, cancel):
            out = {}
            for k, p in enumerate(paths):
                progress(k / max(1, len(paths)), f"Reading audio: {os.path.basename(p)}")
                a = load_audio(p)
                out[p] = (a, envelope_ms(a), detect.bang_candidates(a))
            return out

        def done(res):
            for p, (a, e, b) in res.items():
                self.audio[p], self.env[p], self.bangs[p] = a, e, b
            self._load_timeline()
            self.goto_beep()
            self._load_playback_audio()
            if analyze and self.n_tracks() == 1 and self._from_above() and not self.active_track().trace:
                # A clip shot from above starts with finding the shooter. A silent one is done
                # after that: there is no beep or shot in it to look for.
                heard = any(np.asarray(self.audio.get(t.video_path)).size > 1 and
                            np.abs(self.audio[t.video_path]).max() > 0 for t in pr.tracks[:1]
                            if self.audio.get(t.video_path) is not None)
                self.find_shooter(then=self._offer_analysis if heard else None)
            elif analyze:
                self._offer_analysis()
        self._run(job, done, "Loading…")

    def _load_playback_audio(self):
        """Full-quality stereo copy for listening, decoded at the sound card's own rate (background)."""
        if not hasattr(self, "play_audio"):
            self.play_audio = {}
        if not app_settings.get().hq_playback:      # Settings ▸ Sound ▸ Playback quality
            return
        rate = self.sound.rate()
        paths = [t.video_path for t in self.project.tracks[:self.n_tracks()]
                 if (t.video_path, rate) not in self.play_audio]
        if not paths:
            return
        w = Worker(lambda progress, cancel: {p: load_playback_audio(p, rate) for p in paths}, self)
        self.workers.append(w)

        def done(res):
            from .audio import _log
            for p, a in res.items():
                peak = int(np.abs(a).max()) if a.size else 0
                _log(f"playback copy {os.path.basename(p)}: {a.shape} at {rate} Hz, peak {peak}"
                     + ("" if peak else " -> not used, falling back to the analysis copy"))
                if peak:                       # an empty or silent copy is never used
                    self.play_audio[(p, rate)] = a
            if self.playing:
                self._sync_audio()            # switch to the good copy right away
        w.done.connect(done)
        w.finished.connect(lambda: self.workers.remove(w) if w in self.workers else None)
        w.start()

    def _sound_source(self, path, start):
        """Best available audio for listening: the full-quality copy, else the analysis copy."""
        rate = self.sound.rate()
        hq = getattr(self, "play_audio", {}).get((path, rate))
        if app_settings.get().hq_playback and hq is not None and hq.size and self.sound.rate() == rate:
            return (hq, start, 1.0, rate)
        return (self.audio.get(path), start, 1.0)

    def _offer_analysis(self):
        """Ask instead of analysing automatically – and ask for the shot timer result, which is what
        tells the app where the stage ends (without it every later bang in the video would count)."""
        if not app_settings.get().ask_timer:          # Settings ▸ Detection
            if QMessageBox.question(self, "Analyse video", "Find the start beep and shots now?") == QMessageBox.Yes:
                self.analyze(keep_beep=False)
            return
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QSpinBox
        n = self.n_tracks()
        tracks = self.project.tracks[:n]
        dlg = QDialog(self)
        dlg.setWindowTitle("Analyse video")
        lay = QVBoxLayout(dlg)
        intro = QLabel(f"Find the start beep and shots in the video{'s' if n > 1 else ''} now?<br><br>"
                       "<b>Shot timer result</b> (recommended): the app then ignores everything after the "
                       "stage's end and picks exactly the rounds fired, so shots from neighbouring bays "
                       "and later noise can't be counted. Leave empty if you don't have it.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        rows = []
        for t in tracks:
            box = QGroupBox(t.shooter.name() or "Shooter")
            f = QFormLayout(box)
            tm = QDoubleSpinBox()
            tm.setRange(0, 999.99)
            tm.setDecimals(2)
            tm.setSuffix(" s")
            tm.setSpecialValueText("not entered")
            tm.setValue(t.shooter.official_time)
            rd = QSpinBox()
            rd.setRange(0, 999)
            rd.setSpecialValueText("not entered")
            rd.setValue(t.shooter.rounds_fired)
            f.addRow("Time", tm)
            f.addRow("Rounds fired", rd)
            ssi_b = QPushButton("Fetch time from Shoot'n Score It…")

            def fetch(_=False, t=t, tm=tm):
                from .ssi_dialog import SSIImportDialog
                d = SSIImportDialog(t.shooter.first_name, t.shooter.last_name, dlg)
                if d.exec():
                    got = d.public_row.time if d.public_row is not None else (d.card.time if d.card else None)
                    if got:
                        tm.setValue(got)
            ssi_b.clicked.connect(fetch)
            f.addRow("", ssi_b)
            lay.addWidget(box)
            rows.append((t, tm, rd))
        bb = QDialogButtonBox()
        yes = bb.addButton("Analyse now", QDialogButtonBox.AcceptRole)
        bb.addButton("Not now", QDialogButtonBox.RejectRole)
        yes.setDefault(True)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not dlg.exec():
            self.statusBar().showMessage("Not analysed – press 'Find beep + shots' when you're ready.", 8000)
            return
        changed = [(t, tm.value(), rd.value()) for t, tm, rd in rows
                   if (tm.value(), rd.value()) != (t.shooter.official_time, t.shooter.rounds_fired)]
        if changed:
            def f(_tr):
                for t, tmv, rdv in changed:
                    t.shooter.official_time, t.shooter.rounds_fired = tmv, rdv
            self._edit(f)
        self.analyze(keep_beep=False)

    # ============================================================== helpers
    def _run(self, fn, on_done, title, cancellable=False):
        dlg = QProgressDialog(title, "Cancel" if cancellable else None, 0, 1000, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        dlg.setAutoClose(True)
        w = Worker(fn, self)
        self.workers.append(w)
        w.progress.connect(lambda v, m: (dlg.setValue(int(v * 1000)), dlg.setLabelText(m or title)))
        if cancellable:
            dlg.canceled.connect(lambda: setattr(w, "cancelled", True))

        def fin(res):
            dlg.setValue(1000)
            dlg.close()
            on_done(res)

        def fail(msg):
            dlg.close()
            if "cancelled" in msg:
                # Escape cancels a progress dialog, which is easy to do by accident. Say so, rather
                # than leaving the person thinking it finished.
                self.statusBar().showMessage("Cancelled. Nothing was written.", 6000)
                return
            QMessageBox.critical(self, "Error", msg[:3000])
        w.done.connect(fin)
        w.failed.connect(fail)
        w.finished.connect(lambda: self.workers.remove(w) if w in self.workers else None)
        w.start()

    def active_index(self) -> int:
        return self.view[1] if self.view[0] == "edit" else 0

    def active_track(self):
        return self.project.tracks[self.active_index()] if self.project else None

    def _active_src_time(self) -> float:
        if self.view[0] == "edit":
            return self.pos
        return self.composer.src_time(0, self.pos)

    def _edit(self, fn, refresh=True, manual=True):
        if not self.project:
            return
        self.begin_edit("edit shots")
        fn(self.active_track())
        if manual:
            self._corrected(self.active_index())
        if refresh:
            self.refresh()

    def _score_edited(self):
        self.touch()
        """Hits / time changed on the panel: redraw the overlay and the warnings, no reanalysis."""
        if not self.project:
            return
        self.refresh()

    # ------------------------------------------------ learning from corrections
    def _corrected(self, i: int):
        """Shots / beep / last shot changed by hand: learn from this stage shortly (in the background)."""
        tr = self.project.tracks[i]
        tr.hand_edited = True
        if not tr.learn_id:
            import uuid
            tr.learn_id = uuid.uuid4().hex[:16]
        st = app_settings.get()
        if self.brain is None or not (st.use_ai and st.learn_while_editing):
            return
        self._learn_pending.add(i)
        self._learn_timer.start()          # restarts: waits until you pause for a few seconds

    def _learn_jobs(self, idxs):
        jobs = []
        for i in idxs:
            if i >= len(self.project.tracks):
                continue
            t = self.project.tracks[i]
            a = self.audio.get(t.video_path)
            if t.beep_time is None or len(t.sorted_shots()) < 3 or a is None or a.size == 0:
                continue
            if not t.learn_id:
                import uuid
                t.learn_id = uuid.uuid4().hex[:16]
            jobs.append((copy.deepcopy(t), a, learn.family_for_camera(camera_of(self.project, t))))
        return jobs

    def _learn_compute(self, jobs, min_split, progress=lambda v, m="": None):
        """Features of every bang (sound + gun movement in the video) labelled by your final shots.

        Each shooter's video is learned under its own kind of footage, so a side-by-side stage that
        mixes a head-cam with a drone clip teaches the right model on each side.
        """
        out = []
        for k, (t, a, fam) in enumerate(jobs):
            end = t.stop_time
            if end is None and t.sorted_shots():
                end = t.sorted_shots()[-1] + 0.6       # bangs well after your last shot aren't the stage
            cand = learn.candidate_bangs(a, t.beep_time, end, min_split)
            times, y = learn.label_stage(cand, t.sorted_shots())
            X = learn.stage_features(fam, a, t.video_path, times, t.beep_time, t.gun_roi,
                                     progress=lambda v, m="": progress((k + v) / len(jobs), "Learning: " + m))
            out.append((t.learn_id, X, y, learn.shooter_key(t.shooter), t.hand_edited, t.shooter.name(), fam))
        return out

    def _learn_store(self, res):
        for key, X, y, who, manual, _, fam in res:
            self.brain.add_stage(fam, key, X, y, shooter=who, manual=manual)
        self._update_ai_status()

    def _learn_now(self):
        """Timer fired: learn from the stages corrected since last time, in a background thread."""
        if not self.project or self.brain is None or not self._learn_pending:
            return
        if self._learn_worker is not None:          # still busy with the previous round: try again soon
            self._learn_timer.start()
            return
        idxs, self._learn_pending = sorted(self._learn_pending), set()
        jobs = self._learn_jobs(idxs)
        if not jobs:
            return
        min_split = self.min_split.value() / 1000
        w = Worker(lambda progress, cancel: self._learn_compute(jobs, min_split), self)
        self._learn_worker = w
        self.workers.append(w)
        self.ai_status.setText("Learning from your corrections…")

        def done(res):
            self._learn_store(res)
            names = ", ".join(r[5] for r in res)
            self.statusBar().showMessage(f"AI learned from your corrections ({names}).", 5000)

        def finished():
            self._learn_worker = None
            if w in self.workers:
                self.workers.remove(w)
            if self._learn_pending:
                self._learn_timer.start()
        w.done.connect(done)
        w.failed.connect(lambda msg: self.statusBar().showMessage("AI learning failed: " + str(msg)[:200], 8000))
        w.finished.connect(finished)
        w.start()

    def _learn_flush(self):
        """Before the stage goes away (new stage, open, quit): learn what's still pending, right away."""
        if not self._learn_pending or not self.project or self.brain is None:
            return
        self._learn_timer.stop()
        idxs, self._learn_pending = sorted(self._learn_pending), set()
        jobs = self._learn_jobs(idxs)
        if jobs:
            try:
                self.statusBar().showMessage("Learning from your corrections…")
                QApplication.processEvents()
                self._learn_store(self._learn_compute(jobs, self.min_split.value() / 1000))
            except Exception:  # noqa: BLE001 – learning must never block closing
                traceback.print_exc()

    # ------------------------------------------------------------- history
    def _state(self) -> dict:
        """The project as plain data. The history itself is not part of what it describes."""
        d = json.loads(self.project.to_json())
        d.pop("history", None)
        return d

    def begin_edit(self, label: str = "edit"):
        """Remember how things look before a change; refresh() records what it came to."""
        if self.project and self._pending is None:
            self._pending = (self._state(), label)

    def commit_edit(self):
        if not self._pending or not self.project:
            return
        old, label = self._pending
        self._pending = None
        if self.history.push(old, self._state(), label):
            self.touch()
        self._update_history_actions()

    def _apply_state(self, state: dict):
        """Put a state back. Light where it can be - reopening the videos is the slow part."""
        blob = self.project.history
        paths_before = [t.video_path for t in self.project.tracks]
        pr = Project.from_json(json.dumps(state))
        pr.history = blob
        if [t.video_path for t in pr.tracks] != paths_before:
            self.project_path_keep = self.project_path
            self.load_project(pr, analyze=False)    # the videos themselves changed
            return
        self.project = pr
        self.selected = -1
        self.refresh()

    def undo(self):
        if not self.project:
            return
        self._pending = None
        state = self.history.undo(self._state())
        if state is None:
            self.statusBar().showMessage("Nothing left to undo.", 3000)
            return
        label = self.history.redo_label()
        self._apply_state(state)
        self.touch()
        self._update_history_actions()
        self.statusBar().showMessage(f"Undid {label}." if label else "Undone.", 3000)

    def redo(self):
        if not self.project:
            return
        self._pending = None
        label = self.history.redo_label()
        state = self.history.redo(self._state())
        if state is None:
            self.statusBar().showMessage("Nothing to redo.", 3000)
            return
        self._apply_state(state)
        self.touch()
        self._update_history_actions()
        self.statusBar().showMessage(f"Redid {label}." if label else "Redone.", 3000)

    def _update_history_actions(self):
        a, b = getattr(self, "act_undo", None), getattr(self, "act_redo", None)
        if a is not None:
            a.setEnabled(self.history.can_undo())
            a.setText(f"Undo {self.history.undo_label()}".strip() if self.history.can_undo() else "Undo")
        if b is not None:
            b.setEnabled(self.history.can_redo())
            b.setText(f"Redo {self.history.redo_label()}".strip() if self.history.can_redo() else "Redo")

    # ============================================================ analysis
    def analyze(self, keep_beep: bool):
        if not self.project:
            return
        idxs = list(range(self.n_tracks()))
        if keep_beep and self.view[0] == "edit":
            idxs = [self.view[1]]
        params = detect.ShotParams(sensitivity=self.sens.value() / 100, min_split=self.min_split.value() / 1000)
        st = app_settings.get()
        strictness = st.recoil_strictness / 100
        min_split = self.min_split.value() / 1000
        tracks = [copy.deepcopy(self.project.tracks[i]) for i in idxs]
        # each shooter's video can be a different kind, so the logic is chosen per shooter
        cams = [camera_of(self.project, t) for t in tracks]
        fams = [learn.family_for_camera(c) for c in cams]
        fam = fams[0]
        margins = [detect.gate_margin(f, self.sens.value() / 100) for f in fams]
        margin = margins[0]
        # each shooter's personal model (their own corrected stages weigh more), else the general one
        models = [self.brain.model(f, learn.shooter_key(t.shooter)) if (self.brain and st.use_ai) else None
                  for f, t in zip(fams, tracks)]
        audio = {t.video_path: self.audio.get(t.video_path) for t in tracks}

        a_of = audio

        def job(progress, cancel):
            from concurrent.futures import ThreadPoolExecutor
            share = [0.0] * len(tracks)

            def finish(t, shots, conf):
                """No two shots closer than the shortest split: keep each group's loudest bang."""
                kept, dropped = detect.enforce_min_split(a_of[t.video_path], shots, min_split)
                cmap = dict(zip(shots, conf))
                t.set_shots(kept, [cmap.get(x, -1.0) for x in kept])
                t.rejected += dropped
                t.rejected_why += ["echo"] * len(dropped)

            def analyse_one(k, t):
                a = audio[t.video_path]
                model = models[k]
                cam = cams[k]
                fam = fams[k]
                margin = margins[k]
                req_visual = cam != CAMERA_HUD and st.require_visual
                use_recoil = cam == CAMERA_HUD and st.recoil_check

                def prog(v, m=""):
                    share[k] = v
                    progress(sum(share) / len(tracks), f"{t.shooter.name()}: {m}")
                if a is None or a.size == 0:
                    raise RuntimeError(f"No audio track found in {t.video_path}. Set beep and shots manually.")
                if not keep_beep or t.beep_time is None:
                    prog(0.05, "finding start beep")
                    b = detect.detect_beep(a)
                    t.beep_time = b.time if b else None
                    t.stop_time = None
                if t.beep_time is None:
                    return t, "No start beep found – scrub to the beep and press B, then 'Re-detect shots'."
                t.rejected, t.rejected_by, t.rejected_why = [], "", []

                def gate(times):
                    """Drop bangs much quieter than the stage's shots; show the near-misses."""
                    keep, lv, ref = detect.loudness_gate(a, times, margin)
                    near = [x for x, k, l in zip(times, keep, lv) if not k and l >= ref - margin - detect.GATE_SHOW]
                    t.rejected += near
                    t.rejected_why += ["quiet"] * len(near)
                    return [x for x, k in zip(times, keep) if k]

                sh = t.shooter
                if sh.official_time > 0 and model is not None:
                    # timer result known + trained AI: the bangs up to the official time, the N that look
                    # most like this shooter's shots (sound + gun movement) rather than simply the loudest
                    prog(0.15, "matching shots to the shot timer (AI)")
                    end = t.beep_time + sh.official_time + 0.08
                    cand = learn.candidate_bangs(a, t.beep_time, end, min_split)
                    X = learn.stage_features(fam, a, t.video_path, cand, t.beep_time, t.gun_roi,
                                             progress=lambda v, m="": prog(0.2 + 0.8 * v, m + " (AI)"))
                    pr = np.asarray(model.prob(X) if len(cand) else [])
                    n = sh.rounds_fired or int((pr >= 0.5).sum())
                    top = set(np.argsort(-pr)[:n].tolist()) if len(cand) else set()
                    shots = [c for k2, c in enumerate(cand) if k2 in top]
                    conf = [float(pr[k2]) for k2 in range(len(cand)) if k2 in top]
                    rest = [c for k2, c in enumerate(cand) if k2 not in top]
                    t.rejected, t.rejected_why, t.rejected_by = rest, ["ai"] * len(rest), "ai"
                    finish(t, shots, conf)
                    return t, None
                if sh.official_time > 0:
                    # timer result known: only bangs up to the official time, and the N loudest
                    prog(0.3, "matching shots to the shot timer")
                    shots, rest = detect.pick_by_timer(a, t.beep_time, sh.official_time, sh.rounds_fired,
                                                       min_split=min_split)
                    t.rejected, t.rejected_why = rest, ["count"] * len(rest)
                    t.rejected_by = "count"
                    finish(t, shots, [-1.0] * len(shots))
                    return t, None
                if model is not None:
                    prog(0.15, "finding bangs (AI)")
                    cand = gate(learn.candidate_bangs(a, t.beep_time, t.stop_time, min_split))
                    X = learn.stage_features(fam, a, t.video_path, cand, t.beep_time, t.gun_roi,
                                             progress=lambda v, m="": prog(0.2 + 0.8 * v, m + " (AI)"))
                    pr = model.prob(X) if len(cand) else []
                    shots = [c for c, q in zip(cand, pr) if q >= 0.5]
                    conf = [float(q) for q in pr if q >= 0.5]
                    ai_no = [c for c, q in zip(cand, pr) if q < 0.5]
                    t.rejected += ai_no
                    t.rejected_why += ["ai"] * len(ai_no)
                    t.rejected_by = "ai"
                    finish(t, shots, conf)
                    return t, None
                prog(0.15, "finding shots")
                shots = gate(detect.detect_shots(a, t.beep_time, t.stop_time, params))
                conf = [-1.0] * len(shots)
                if shots and use_recoil:
                    prog(0.2, "checking gun recoil")
                    res = detect.recoil_check(t.video_path, shots, t.gun_roi,
                                              progress=lambda v, m="": prog(0.2 + 0.8 * v, m))
                    ok = detect.recoil_accept(res, strictness)
                    no_recoil = [s for s, k in zip(shots, ok) if not k]
                    t.rejected += no_recoil
                    t.rejected_why += ["recoil"] * len(no_recoil)
                    t.rejected_by = "recoil"
                    conf = [min(1.0, r.score / 12.0) for r, k in zip(res, ok) if k]
                    shots = [s for s, k in zip(shots, ok) if k]
                elif shots:
                    md = detect.compute_motion(t.video_path, t.beep_time, shots[-1] + 0.3,
                                               progress=lambda v, m="": prog(0.2 + 0.8 * v, m))
                    conf = detect.visual_confidence(shots, md)
                    if req_visual:
                        keep = [i for i, c in enumerate(conf) if c < 0 or c >= 0.25]
                        shots, conf = [shots[i] for i in keep], [conf[i] for i in keep]
                finish(t, shots, conf)
                return t, None

            # both shooters are analysed at the same time in side-by-side mode
            with ThreadPoolExecutor(max_workers=len(tracks)) as ex:
                futs = [ex.submit(analyse_one, k, t) for k, t in enumerate(tracks)]
                return [f.result() for f in futs]

        def done(res):
            self.begin_edit("analysis")
            msgs = []
            for i, (t, msg) in zip(idxs, res):
                t.hand_edited = False          # fresh detection; learning starts again when you correct it
                self.project.tracks[i] = t
                if msg:
                    msgs.append(f"{t.shooter.name()}: {msg}")
            self.selected = -1
            self._load_timeline()
            self.timeline.zoom_to_course()
            self.goto_beep()
            if msgs:
                QMessageBox.information(self, "Analysis", "\n".join(msgs))
        self._run(job, done, "Analysing…", cancellable=False)

    # =============================================================== AI learning
    def _update_ai_status(self):
        """One quiet line under Detection saying which app-wide options shape the analysis."""
        if not self.project:
            self.ai_status.setText("")
            return
        st = app_settings.get()
        bits = []
        if not st.use_ai:
            bits.append("AI shot model off")
        elif self.brain is None:
            bits.append("AI learning unavailable")
        else:
            tr = self.active_track()
            fam = learn.family_for_camera(camera_of(self.project, tr)) if tr else "hud"
            full = self.brain.status(fam, learn.shooter_key(tr.shooter) if tr else "")
            bits.append("AI shot model active" if "active" in full.lower() else "AI shot model still learning")
            self.ai_status.setToolTip(full)
        if self.project.mode == MODE_HUD and st.recoil_check:
            bits.append("recoil check on")
        if self.project.mode != MODE_HUD and st.require_visual:
            bits.append("visual confirmation on")
        self.ai_status.setText(" · ".join(bits) + "  <a href='s' style='color:#c9a96e'>Settings…</a>")

    def open_settings(self, page: str = "General"):
        from .settings_dialog import SettingsDialog
        old = app_settings.get()
        self.stop_play()
        dlg = SettingsDialog(self, page if isinstance(page, str) else "General")
        if not dlg.exec():
            return
        st = app_settings.get()
        self._apply_settings()
        s = getattr(self, "saver", None)
        if s is not None:                   # the setting may have just been changed
            st2 = app_settings.get()
            s.enabled = bool(st2.autosave)
            s.interval = float(st2.autosave_secs)
        # new detection defaults also go into the controls on the analysis page
        if st.sensitivity != old.sensitivity:
            self.sens.setValue(st.sensitivity)
        if st.min_split_ms != old.min_split_ms:
            self.min_split.setValue(st.min_split_ms)
        if self.project and (st.hq_playback, st.sound_device) != (old.hq_playback, old.sound_device):
            self._load_playback_audio()               # new output may run at another rate
        keys = ("preroll", "postroll", "end_screen", "max_height", "crf", "ghost_opacity")
        if self.project and any(getattr(st, k) != getattr(old, k) for k in keys):
            st.apply_export_defaults(self.project.export)
            self.refresh()
        if st.preview_max_w != old.preview_max_w or st.hwaccel != old.hwaccel:
            self._drop_streams()

    def _apply_settings(self):
        st = app_settings.get()
        media.HWACCEL = st.hwaccel
        export_mod.GPU = st.gpu_export
        self.sound.set_device(st.sound_device)
        self.sound.volume = st.volume / 100
        self._update_ai_status()

    def _drop_streams(self):
        """Preview settings changed: reopen the decoders at the new size."""
        self._close_streams()
        self._shown = {}
        if self.project:
            self.seek(self.pos)

    def teach_ai(self, silent=False):
        if not self.project or self.brain is None:
            return
        idxs = [self.view[1]] if self.view[0] == "edit" else list(range(self.n_tracks()))
        jobs = self._learn_jobs(idxs)
        if not jobs:
            if not silent:
                QMessageBox.information(self, "Teach AI", "Set the beep and correct the shots first (at least 3 shots).")
            return
        min_split = self.min_split.value() / 1000

        def job(progress, cancel):
            return self._learn_compute(jobs, min_split, progress)

        def done(res):
            self._learn_store(res)
            tr = self.active_track()
            fam = jobs[0][2]
            msg = "Learned from this stage. " + self.brain.status(fam, learn.shooter_key(tr.shooter) if tr else "")
            if silent:
                self.statusBar().showMessage(msg, 10000)
            else:
                QMessageBox.information(self, "Teach AI", msg)
        if silent:
            w = Worker(job, self)
            self.workers.append(w)
            w.done.connect(done)
            w.finished.connect(lambda: self.workers.remove(w) if w in self.workers else None)
            w.start()
        else:
            self._run(job, done, "Learning from this stage…")

    def reset_ai(self):
        if self.brain is None:
            return
        if QMessageBox.question(self, "Reset AI", "Forget everything the AI has learned from your stages?") \
                == QMessageBox.Yes:
            self.brain.forget()
            self._update_ai_status()

    # =========================================================== AI tracking
    def _track_end(self, t, i, t0):
        # stop at the last shot: nothing after it is part of the run
        end = (t.stop_time or (t.sorted_shots()[-1] if t.sorted_shots() else (t.beep_time or t0) + 30)) \
            + min(0.4, self.project.export.postroll)
        return min(end, self.infos[i].duration)

    def _ensure_alignment(self):
        """Ghost overlay: line up the two videos' bays in the background (once per pair)."""
        pr = self.project
        if not pr or pr.mode != MODE_SBS or pr.layout != "ghost" or self.n_tracks() < 2:
            return
        p1, p2 = pr.tracks[0].video_path, pr.tracks[1].video_path
        if register.cached(p1, p2) is not None or getattr(self, "_aligning", None) == (p1, p2):
            return
        self._aligning = (p1, p2)
        self.statusBar().showMessage("Lining up the two bays for the ghost overlay…")
        w = Worker(lambda progress, cancel: register.align(p1, p2, progress), self)
        self.workers.append(w)

        def done(al):
            self._aligning = None
            self.statusBar().showMessage(f"Bays lined up for the ghost overlay ({al.inliers} matching points, "
                                         f"{al.residual_px:.1f} px).", 8000)
            if self.project is pr:
                self.render()

        def failed(msg):
            self._aligning = None
            box = QMessageBox(QMessageBox.Warning, "Ghost overlay",
                              "Couldn't line up the two bays, so the ghost overlay isn't aligned.\n\n"
                              "Both videos must show the same bay from a similar viewpoint.\n\n"
                              + msg.split("\n")[0], QMessageBox.Ok, self)
            box.setModal(False)
            box.setAttribute(Qt.WA_DeleteOnClose)
            box.show()
        w.done.connect(done)
        w.failed.connect(failed)
        w.finished.connect(lambda: self.workers.remove(w) if w in self.workers else None)
        w.start()

    def _from_above(self) -> bool:
        """Is this clip shot from above, and so traced by the top-down tracker?

        The stage's mode is not the answer. A single-video stage is in HUD mode whether it was
        filmed from a chest cam or a drone hovering over the bay, and the camera is a setting
        of its own on the clip - so asking the mode sent every drone clip in a HUD stage to
        the person detector, which cannot see anybody from straight above. The box was drawn,
        nothing was found in it, and the trace never reached the tracker that was built for
        exactly that picture.
        """
        t = self.active_track()
        return self.project is not None and t is not None and \
            camera_of(self.project, t) == CAMERA_TOPDOWN

    def _run_tracking(self, t0, seed_box, label):
        t = self.active_track()
        i = self.active_index()
        end = self._track_end(t, i, t0)
        path = t.video_path
        info = self.infos[i]
        if self._from_above():
            return self._run_topdown_tracking(t, i, t0, seed_box)

        def job(progress, cancel):
            pts, sizes = None, []
            if people.available():
                pts = people.track_person(path, t0, end, seed_box, progress, sizes=sizes)
            if pts is None:                       # no person detected there (e.g. straight-down drone view)
                pts = detect.track_shooter(path, t0, end, seed_box, progress)
                bw, bh = (seed_box[2], seed_box[3]) if len(seed_box) >= 4 else (0.0, 0.0)
                sizes = [max(bh, bw * info.width / max(1, info.height))] if bh > 0.01 else []
            # The limits the user drew are binding here too. Only the top-down tracker ever
            # consulted them, so on every other path the trace sailed straight through the
            # fault lines and redrawing them changed nothing at all.
            pts, held = faultlines.hold_inside(
                pts or [], list(getattr(t, "shoot_area", []) or []),
                list(getattr(t, "shoot_path", []) or []))
            return pts, (float(np.median(sizes)) if sizes else 0.0), held

        def done(res):
            pts, size, held = res

            def apply(tr):
                tr.trace = [q for q in tr.trace if q[0] < t0] + list(pts)
                tr.trace_by, tr.trace_full, tr.trace_stops = "", [], []
                if size > 0:
                    tr.trace_size = size
            self._edit(apply)
            if pts and held > len(pts) * 0.4:
                # Most of the trace landed outside the drawn limits. The tracker that honours
                # them properly is the top-down one, and it only runs when the camera is set
                # to top-down; on any other setting this is all that holds the trace in.
                QMessageBox.warning(
                    self, "Tracking",
                    f"{held} of {len(pts)} tracked points fell outside the limits you drew, so "
                    "they were held at the last known position.\n\nIf this is straight-down "
                    "footage, set the stage to Top-down and track again: that tracker searches "
                    "only inside the lines, instead of being pulled back inside afterwards.")
            elif pts and pts[-1][0] < end - 0.5:
                QMessageBox.information(self, "Tracking",
                                        f"Lost the shooter at {pts[-1][0]:.2f} s. Scrub there and draw "
                                        "a box around the shooter to continue the trace.")
            elif label:
                self.statusBar().showMessage(label, 10000)
            if held:
                applog.step("tracking", held_inside=held, of=len(pts))
        self._run(job, done, "Tracking shooter…")

    def next_person(self, *_):
        """The fastest was not the shooter: follow the next fastest, without searching again."""
        t = self.active_track()
        rest = self._runners_up.get(t.video_path, []) if t is not None else []
        if not rest:
            return
        self.stop_play()
        self._run_topdown_tracking(t, self.active_index(), None, None, who=rest[0], rest=rest[1:])

    def _show_next(self):
        t = self.active_track()
        self.btn_next.setEnabled(bool(t is not None and self._runners_up.get(t.video_path)))

    def find_shooter(self, *_, then=None):
        """Look through the whole clip for the fastest-moving person, and follow them."""
        t = self.active_track()
        if self.project is None or t is None or not t.video_path:
            return
        self.stop_play()
        self._run_topdown_tracking(t, self.active_index(), None, None, then=then)

    def _major_toggled(self, on):
        i = self.active_index()
        info = self.infos[i]
        self._edit(lambda t: t.show_trace(bool(on), info.width / max(1, info.height)))

    def _run_topdown_tracking(self, t, i, t_seed, seed_box, then=None, who=None, rest=()):
        """Straight-down video: trace the whole stage forwards and backwards from the moment the
        shooter was marked; on silent video, suggest the start signal from the first movement."""
        info = self.infos[i]
        path = t.video_path
        auto = seed_box is None
        # A start signal the app set itself, from the wrong person's first movement, goes with them.
        guessed = getattr(self, "_guessed_start", {}).get(path)
        if who is not None and guessed is not None and t.beep_time == guessed:
            self._edit(lambda tr: setattr(tr, "beep_time", None))
        need_start = t.beep_time is None

        def span(at):
            """What to follow, given a moment the shooter is known to be running or marked."""
            if auto and (t.beep_time is None or t.beep_time > at):
                return 0.0, info.duration               # no usable start: take the whole clip
            a = max(0.0, (t.beep_time if t.beep_time is not None else at) - 4.0)
            b = max(self._track_end(t, i, at), at + 1.0)
            return min(a, max(0.0, at - 1.0)), min(info.duration, b)
        lo, hi = (0.0, info.duration) if auto else span(t_seed)
        aspect = info.width / max(1, info.height)
        found_at = {}

        area = list(getattr(t, "shoot_area", []) or [])
        walk = list(getattr(t, "shoot_path", []) or [])
        applog.step("box tracking", camera=camera_of(self.project, t), mode=self.project.mode,
                    seed="find the fastest" if auto else
                    f"{seed_box[0]:.3f},{seed_box[1]:.3f} {seed_box[2]:.3f}x{seed_box[3]:.3f}",
                    at="-" if auto else f"{t_seed:.2f}", lo=f"{lo:.2f}", hi=f"{hi:.2f}", video=os.path.basename(path),
                    fault_lines=(f"{len(area)} drawn" if area else "not drawn"),
                    walked_path=(f"{len(walk)} drawn" if walk else "not drawn"))

        def job(report, cancel):
            nonlocal t_seed, seed_box, lo, hi, who, rest

            def progress(v, m=""):
                if cancel():
                    raise RuntimeError("cancelled")
                report((0.45 * v if part == "find" else 0.45 + 0.55 * v) if auto else v, m)
            # A box the user drew is the answer to "which one is the shooter", and nothing else
            # gets a vote. Without one it is whoever moved fastest in the whole clip: nobody
            # else on a stage sprints.
            part = "find" if who is None else "follow"
            if auto:
                if who is None:
                    who = autofind.fastest(path, 0.0, info.duration, progress=progress, area=area, walk=walk)
                    if who is None:
                        return [], 0.0, None, 0, ""
                    rest = [q for q in who["others"] if q["person"] >= 0.25]
                found_at.update(who)
                t_seed, seed_box = who["t"], who["box"]
                lo, hi = span(who["at"])
                applog.step("found", at=f"{t_seed:.2f}", speed=f"{who['speed']:.0f}", next=f"{who.get('next', 0.0):.0f}",
                            box=" ".join(f"{q:.3f}" for q in seed_box), lo=f"{lo:.2f}", hi=f"{hi:.2f}")
            part = "follow"
            sizes = []
            mem = track_memory.TrackMemory()
            sh = self.active_track().shooter if self.active_track() else None
            known = mem.hist(sh) if sh is not None else None
            learned = []
            # Follow what the box is made of rather than the exact pixels that were in it.
            # A shooter seen from above or from off to the side turns constantly, and a patch
            # of someone facing north matches the same person facing east hardly at all,
            # which is what used to make the trace let go and then sit on the gravel.
            by = ""
            if follow.available():
                found, _gaps = follow.follow(path, lo, hi, seed_box, t_seed, progress=progress,
                                             sizes=sizes, area=area, walk=walk)
                if len(found) >= 6:
                    size = float(np.median(sizes)) if sizes else 0.1
                    start = topdown_track.movement_start(path, found, size) if need_start else None
                    if need_start and found_at:
                        start = autofind.left_start(found, size, found_at["at"], aspect, start)
                    return found, size, start, 0, follow.BY
                applog.warn("follow found %d points; trying the colour tracker", len(found))
                sizes.clear()
            pts = box_track.track_box(path, lo, hi, seed_box, seed_t=t_seed,
                                      progress=progress, sizes=sizes, area=area, walk=walk)
            if not pts:
                # Keep the old way as a safety net rather than deleting it: it fails
                # differently, and something is better than a refusal.
                applog.warn("colour tracking found nothing; falling back to patch matching")
                sizes.clear()
                pts = topdown_track.track_topdown(path, lo, hi, seed_box, seed_t=t_seed,
                                                  progress=progress, sizes=sizes,
                                                  known=known, learned=learned)
            if pts and learned and sh is not None:
                mem.remember(sh, learned[0], float(np.median(sizes)) if sizes else 0.0,
                             list(learned[0].shape))
            size = float(np.median(sizes)) if sizes else 0.1
            # The fallback above is the old patch matcher, and it takes no area and no path:
            # when it runs, every limit that was drawn is silently off. Hold the trace inside
            # them here so that is no longer true of whichever tracker ended up running.
            pts, held = faultlines.hold_inside(pts or [], area, walk)
            start = topdown_track.movement_start(path, pts, size) if need_start and pts else None
            return pts, size, start, held, by

        def done(res):
            pts, size, start, held, by = res
            applog.step("box tracking done", points=len(pts or []), size=f"{size:.3f}", held=held)
            if pts and held:
                applog.warn("%d of %d tracked points fell outside the drawn limits", held, len(pts))
            if auto:
                self._runners_up[path] = list(rest)
                self._show_next()
            if not pts and auto:
                QMessageBox.information(
                    self, "Find shooter",
                    "Couldn't pick out the shooter in this clip: "
                    + ("nobody who can be recognised as a person runs in it, or the camera moves too much." if not found_at else
                       "the fastest-moving person was lost straight away.")
                    + "\n\nPause where the shooter is in plain view, press 'Draw box & track' and drag a "
                      "box around them.")
                if then:
                    then()
                return
            if not pts:
                # One message used to cover every cause, which made this impossible to report
                # usefully. The numbers that decide it are in the log and in the message, so a
                # bug report can say which of them was wrong.
                applog.warn("box tracking found nothing: box=%s at %.2fs, range %.2f-%.2f, %s",
                            seed_box, t_seed, lo, hi, path)
                small = seed_box[2] < 0.01 or seed_box[3] < 0.02
                QMessageBox.information(
                    self, "Tracking",
                    ("Couldn't follow the shooter from that box.\n\n"
                     + ("The box was very small, so there was little to recognise them by. Try drawing "
                        "it round the whole body.\n\n" if small else
                        "Try a moment where they stand clear of the RO and others.\n\n"))
                    + f"Looked between {lo:.1f} s and {hi:.1f} s, from {t_seed:.1f} s. If this keeps "
                      "happening, turn on verbose logging under Help and send the log.")
                return

            def apply(tr):
                tr.trace_size = size
                if by == follow.BY:
                    old = [] if auto else (tr.trace_full or tr.trace)
                    tr.trace_full = follow.merge(old, tr.trace_by, pts)
                    tr.show_trace(aspect=aspect)
                elif pts[0][0] >= t_seed - 0.01:      # traced forwards only: keep what came before
                    tr.trace = [q for q in tr.trace if q[0] < t_seed] + list(pts)
                else:
                    tr.trace = list(pts)
                if by != follow.BY:
                    tr.trace_full, tr.trace_stops = [], []
                tr.trace_by = by
                if start is not None and tr.beep_time is None:
                    self._guessed_start[path] = max(0.0, start - 0.2)
                    tr.beep_time = max(0.0, start - 0.2)
            self._edit(apply)
            msg = f"Shooter traced from {pts[0][0]:.1f} s to {pts[-1][0]:.1f} s."
            now = self.active_track()
            if auto:
                msg = (f"Followed the fastest-moving person, from {pts[0][0]:.1f} s to {pts[-1][0]:.1f} s"
                       + (f", with {len(now.trace_stops)} stops" if now is not None and now.trace_stops else "")
                       + ". Not the shooter? Press 'Wrong person – try next', or draw a box around them.")
            if by == follow.BY and now is not None and now.trace:
                holes = [q for q in follow.breaks(now.trace) if q[1] - q[0] > follow.BRIDGE]
                if now.trace[0][0] > lo + 1.0:
                    holes.insert(0, (lo, now.trace[0][0]))
                if now.trace[-1][0] < hi - 1.0:
                    holes.append((now.trace[-1][0], hi))
                if holes:
                    msg += (" Not found " + ", ".join(f"{a:.1f}–{b:.1f} s" for a, b in holes[:4])
                            + ": the line is broken there. Draw a box at one of those moments to fill it in.")
            if start is not None and need_start:
                msg += (f"\n\nNo start beep in this video, so the start signal was set from the shooter's first "
                        f"movement at {start:.2f} s (start = {max(0.0, start - 0.2):.2f} s). Check it: scrub to "
                        "the moment and press B to correct.")
                box = QMessageBox(QMessageBox.Information, "Tracking", msg, QMessageBox.Ok, self)
                box.setModal(False)
                box.setAttribute(Qt.WA_DeleteOnClose)
                box.show()
            self.statusBar().showMessage(msg.replace("\n\n", " "), 20000 if auto else 10000)
            if then:
                then()
        self._run(job, done, "Tracking the shooter (top-down)…", cancellable=True)

    # =========================================================== tracking
    def start_area(self):
        """Trace the fault lines once, and the trace can never leave them again."""
        if not self.project:
            return
        if self.view[0] != "edit":
            self.view_box.setCurrentIndex(0)
        self.stop_play()
        self.video.set_area_mode(True)
        self.video.setFocus()

    def start_path(self):
        """Trace the line the shooter walks: the tightest limit of the three."""
        if not self.project:
            return
        if self.view[0] != "edit":
            self.view_box.setCurrentIndex(0)
        self.stop_play()
        self.video.set_area_mode(
            True, "Click along the path the shooter walks – Enter to finish, Esc to cancel",
            closed=False)
        self.video.setFocus()

    def _path_drawn(self, pts):
        line = [(float(x), float(y)) for x, y in pts]

        def add(t):
            t.shoot_path = faultlines.regions_of(getattr(t, "shoot_path", []), min_pts=2) + [line]
        self._edit(add)
        t = self.active_track()
        paths = faultlines.regions_of(getattr(t, "shoot_path", []), min_pts=2) if t else [line]
        self.video.set_paths(paths)
        self.statusBar().showMessage(
            f"Path set: {len(paths)} line{'s' if len(paths) != 1 else ''}. The trace stays on "
            f"it, with room either side.", 9000)

    def detect_area(self):
        """Suggest the shooting area by finding the markings, which are red on every stage."""
        if not self.project:
            return
        t = self.active_track()
        if t is None or not t.video_path:
            return
        i = self.active_index()
        frame = media.grab_frame(t.video_path, self.pos, self.infos[i].width)
        if frame is None:
            QMessageBox.information(self, "Find fault lines",
                                    "Could not read a frame here. Scrub somewhere else and try again.")
            return
        pts = faultlines.detect(frame)
        if not pts:
            QMessageBox.information(
                self, "Find fault lines",
                "No red markings stood out in this frame. Scrub to a frame where more of the "
                "fault lines are in shot, or draw the area by hand.")
            return
        self._area_drawn(pts)
        self.statusBar().showMessage(
            f"Suggested a shooting area from the markings ({len(pts)} corners). Check it; "
            f"'Clear area' and draw it by hand if it is wrong.", 12000)

    def _area_drawn(self, pts):
        """Each drawing adds a region, so a stage with two shooting boxes can have both."""
        region = [(float(x), float(y)) for x, y in pts]

        def add(t):
            t.shoot_area = faultlines.regions_of(getattr(t, "shoot_area", [])) + [region]
        self._edit(add)
        t = self.active_track()
        regions = faultlines.regions_of(getattr(t, "shoot_area", [])) if t else [region]
        self.video.set_area(regions)
        self.statusBar().showMessage(
            f"Shooting area: {len(regions)} region{'s' if len(regions) != 1 else ''}, "
            f"{len(region)} corners on the last one. Draw again to add another; "
            f"the trace stays inside them.", 9000)

    def clear_area(self):
        def wipe(t):
            t.shoot_area = []
            t.shoot_path = []
        self._edit(wipe)
        self.video.set_area([])
        self.video.set_paths([])
        self.statusBar().showMessage("Areas and paths cleared; the whole frame is in play again.", 6000)

    def start_box(self):
        if not self.project:
            return
        if self.view[0] != "edit":
            self.view_box.setCurrentIndex(0)
        self.stop_play()
        self._box_purpose = "shooter"
        self.video.set_box_mode(True)
        self.video.setFocus()

    def start_gun_box(self):
        if not self.project:
            return
        self._box_purpose = "gun"
        if self.view[0] != "edit":
            self.view_box.setCurrentIndex(0)
        self.stop_play()
        self.video.set_box_mode(True, "Drag a box around the gun and hands (Esc to cancel)")
        self.video.setFocus()

    def reset_gun_area(self):
        if self.project:
            self._edit(lambda t: setattr(t, "gun_roi", None))
            self.analyze(keep_beep=True)

    @staticmethod
    def _why(tr):
        """Reason per rejected bang (older projects stored only one reason for all)."""
        old = "ai" if tr.rejected_by == "ai" else "recoil"
        return [tr.rejected_why[k] if k < len(tr.rejected_why) else old for k in range(len(tr.rejected))]

    def restore_rejected(self, i):
        def f(tr):
            if 0 <= i < len(tr.rejected):
                s = tr.rejected.pop(i)
                if i < len(tr.rejected_why):
                    tr.rejected_why.pop(i)
                tr.set_shots(tr.shots + [s], tr.shot_conf + [-1.0])
                self.selected = tr.shots.index(s)
        self._edit(f)

    def _roi_selected(self, x, y, w, h):
        if getattr(self, "_box_purpose", "") == "gun":
            self._box_purpose = ""
            self._edit(lambda t: setattr(t, "gun_roi", (x, y, w, h)))
            self.analyze(keep_beep=True)
            return
        self._run_tracking(self.pos, (x, y, w, h), "Shooter tracked.")

    # ============================================================== editing
    def set_beep_here(self):
        t = self._active_src_time()
        self._edit(lambda tr: setattr(tr, "beep_time", t))

    def add_shot_at(self, t: float):
        def f(tr):
            tr.set_shots(tr.shots + [t], tr.shot_conf + [-1.0])
            self.selected = tr.shots.index(t)
        self._edit(f)

    def delete_shot(self):
        if self.selected < 0:
            return
        i = self.selected

        def f(tr):
            if i < len(tr.shots):
                del tr.shots[i]
                if i < len(tr.shot_conf):
                    del tr.shot_conf[i]
        self.selected = -1
        self._edit(f)

    def review_bangs(self):
        tr = self.active_track()
        if tr is None:
            return
        if tr.beep_time is None or not (tr.shots or tr.rejected):
            return QMessageBox.information(self, "Review bangs", "Analyse the video first (or set the beep).")
        from .review import ReviewDialog
        self.stop_play()
        i = self.active_index()
        dlg = ReviewDialog(copy.deepcopy(tr), self.infos[i].fps, self)
        if not dlg.exec():
            return
        shots, rej, why = dlg.result_lists()

        def f(t):
            before = [s for s in t.shots if s < (t.beep_time or 0.0)]
            t.set_shots(before + shots, [-1.0] * (len(before) + len(shots)))
            t.rejected, t.rejected_why = rej, why
        self._edit(f)

    def clear_all_shots(self):
        tr = self.active_track()
        if tr is None or not (tr.shots or tr.rejected):
            return
        n = len(tr.sorted_shots())
        if QMessageBox.question(self, "Clear all shots",
                                f"Remove all {n} shots for {tr.shooter.name()}?\n\n"
                                "The start beep is kept. You can undo with Ctrl+Z.") != QMessageBox.Yes:
            return

        def f(t):
            t.shots, t.shot_conf, t.rejected, t.rejected_why = [], [], [], []
        self.selected = -1
        self._edit(f)

    def _shot_moved(self, i, t):
        def f(tr):
            c = tr.shot_conf[i] if i < len(tr.shot_conf) else -1.0
            shots = tr.shots[:i] + tr.shots[i + 1:]
            confs = tr.shot_conf[:i] + tr.shot_conf[i + 1:]
            tr.set_shots(shots + [t], confs + [c])
            self.selected = tr.shots.index(t)
        self._edit(f)

    def nudge(self, dt):
        tr = self.active_track()
        if tr is None or not (0 <= self.selected < len(tr.shots)):
            return
        self._shot_moved(self.selected, tr.shots[self.selected] + dt)
        self.seek_src(tr.shots[self.selected])

    def snap_selected(self):
        tr = self.active_track()
        if tr is None or not (0 <= self.selected < len(tr.shots)):
            return
        a = self.audio.get(tr.video_path)
        if a is None:
            return
        self._shot_moved(self.selected, detect.snap_to_onset(a, tr.shots[self.selected]))

    def set_stop_here(self):
        t = self._active_src_time()
        if self._pick_last is not None:          # L while marking the last shot = "it's here"
            self._last_shot_marked(t)
            return
        self._edit(lambda tr: setattr(tr, "stop_time", t))

    # ------------------------------------------------ correcting the time
    def correct_time(self):
        """You know the right time (shot timer): store it, find your last shot, check it against the beep."""
        tr = self.active_track()
        if tr is None or self.view[0] != "edit":
            return QMessageBox.information(self, "Correct time", "Choose a shooter's edit view first.")
        if tr.beep_time is None:
            return QMessageBox.information(self, "Correct time", "Set the start beep first (B).")
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout
        self.stop_play()
        d = QDialog(self)
        d.setWindowTitle("Correct time")
        f = QFormLayout(d)
        info = QLabel(f"The app measures <b>{tr.final_time():.2f} s</b> from the beep to the last shot. "
                      "Enter the time you know is right (e.g. from the shot timer).")
        info.setWordWrap(True)
        f.addRow(info)
        sp = QDoubleSpinBox()
        sp.setRange(0.01, 999.99)
        sp.setDecimals(2)
        sp.setSuffix(" s")
        sp.setValue(tr.shooter.official_time if tr.shooter.official_time > 0 else round(tr.final_time(), 2) or 1.0)
        f.addRow("Correct time", sp)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        sp.selectAll()
        if not d.exec():
            return
        T = float(sp.value())
        self._edit(lambda t: setattr(t.shooter, "official_time", T))
        if tr.stop_time is not None:           # the last shot is already marked on the timeline
            self._pick_last = T
            self._last_shot_marked(tr.stop_time)
        else:
            self._ask_last_shot(T)

    def _ask_last_shot(self, T):
        self._pick_last = T
        self.pick_banner.setText("Click on the timeline where your LAST shot is (or put the playhead there and "
                                 f"press L). The app then measures beep → last shot against your {T:.2f} s. "
                                 "Esc cancels.")
        self.pick_banner.show()
        tr = self.active_track()
        guess = tr.beep_time + T                # show the area where it should be
        span = max(2.0, T * 0.4)
        self.seek_src(guess)
        self.timeline.v0 = max(0.0, guess - span / 2)
        self.timeline.v1 = min(self.timeline.duration, guess + span / 2)
        self.timeline.update()

    def _cancel_pick(self):
        if self._pick_last is not None:
            self._pick_last = None
            self.pick_banner.hide()
        elif getattr(self.video, "box_mode", False):   # Esc also still cancels drawing a box
            self.video.set_box_mode(False)

    def _nearest_bang(self, tr, t, window=0.35):
        a = self.audio.get(tr.video_path)
        pts = list(self.bangs.get(tr.video_path, [])) + tr.sorted_shots() + list(tr.rejected)
        pts = [p for p in pts if abs(p - t) <= window]
        if pts:
            best = float(min(pts, key=lambda p: abs(p - t)))
            # an existing shot marker on the same bang wins (it sits on the exact onset you checked)
            for group in (tr.sorted_shots(), list(tr.rejected)):      # your shots first, then ignored bangs
                same = [s for s in group if abs(s - best) <= 0.02]
                if same:
                    return float(min(same, key=lambda s: abs(s - best)))
            return best
        if a is not None and a.size:
            return float(detect.snap_to_onset(a, t, window=0.05))
        return float(t)

    def _last_shot_marked(self, mark):
        """You showed where the last shot is: take the bang nearest to it and compare beep → bang with your time."""
        T = self._pick_last
        self._pick_last = None
        self.pick_banner.hide()
        tr = self.active_track()
        if T is None or tr is None or tr.beep_time is None:
            return
        last = self._nearest_bang(tr, mark)
        measured = last - tr.beep_time
        diff = measured - T
        if measured <= 0:
            QMessageBox.warning(self, "Correct time", "That point is before the beep – mark the last shot again.")
            return self._ask_last_shot(T)
        if abs(diff) <= 0.015:
            self._apply_time(T, last)
            self.statusBar().showMessage(f"✓ Beep → last shot = {measured:.3f} s, matches your {T:.2f} s. "
                                         "Course of fire set.", 8000)
            return
        # a bang exactly where the timer says the run ended? (timer stopped on another noise)
        at_T = self._nearest_bang(tr, tr.beep_time + T, window=0.05)
        other = at_T if abs(at_T - (tr.beep_time + T)) <= 0.05 and abs(at_T - last) > 0.03 else None
        box = QMessageBox(self)
        box.setWindowTitle("Time doesn't match")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Beep → your last shot (the bang at {last:.3f} s, nearest to where you marked) "
                    f"= <b>{measured:.3f} s</b>.<br>Your time: <b>{T:.2f} s</b> "
                    f"(difference {diff:+.3f} s).<br><br>Which is right?")
        new_beep = last - T
        b_beep = box.addButton(f"Move the beep ({tr.beep_time:.3f} → {new_beep:.3f} s)", QMessageBox.AcceptRole)
        b_other = box.addButton(f"Last shot is the bang at {other:.3f} s", QMessageBox.AcceptRole) if other else None
        b_keep = box.addButton("Keep both – use my time as the result", QMessageBox.AcceptRole)
        b_again = box.addButton("Mark the last shot again", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        if other:
            box.setInformativeText(f"There is a bang {other - tr.beep_time:.2f} s after the beep (at {other:.3f} s) – "
                                   "your timer may have stopped on it.")
        else:
            box.setInformativeText("If the beep was found in the wrong place, move it. If the timer stopped "
                                   "on another noise, keep both.")
        box.exec()
        c = box.clickedButton()
        if c is b_beep:
            self._apply_time(T, last, beep=new_beep)
            self.statusBar().showMessage(f"Beep moved to {new_beep:.3f} s: beep → last shot = {T:.2f} s.", 8000)
        elif b_other is not None and c is b_other:
            self._apply_time(T, other)
            self.statusBar().showMessage(f"Last shot at {other:.3f} s: beep → last shot = "
                                         f"{other - tr.beep_time:.3f} s.", 8000)
        elif c is b_keep:
            self._apply_time(T, last)
            self.statusBar().showMessage(f"Last shot at {last:.3f} s ({measured:.3f} s); result uses your "
                                         f"{T:.2f} s.", 8000)
        elif c is b_again:
            self._ask_last_shot(T)

    def _apply_time(self, T, last, beep=None):
        """Course of fire = beep → last: the last shot is a shot, nothing after it counts."""
        def f(t):
            if beep is not None:
                t.beep_time = beep
            t.shooter.official_time = T
            if not any(abs(s - last) <= 0.015 for s in t.shots):
                if last in t.rejected:
                    k = t.rejected.index(last)
                    t.rejected.pop(k)
                    if k < len(t.rejected_why):
                        t.rejected_why.pop(k)
                t.set_shots(t.shots + [last], t.shot_conf + [-1.0])
            t.stop_time = last + 0.002
        self._edit(f)
        tr = self.active_track()
        k = min(range(len(tr.shots)), key=lambda j: abs(tr.shots[j] - last)) if tr.shots else -1
        if k >= 0:
            self._select_shot(k)

    def stop_at_selected(self):
        tr = self.active_track()
        if tr and 0 <= self.selected < len(tr.shots):
            s = tr.shots[self.selected]
            self._edit(lambda t: setattr(t, "stop_time", s + 0.001))

    def _select_shot(self, i):
        self.selected = i
        tr = self.active_track()
        if tr and 0 <= i < len(tr.shots):
            self.seek_src(tr.shots[i])
        self.refresh(render=False)

    def _select_rel(self, d):
        tr = self.active_track()
        if not tr or not tr.shots:
            return
        i = max(0, min(len(tr.shots) - 1, (self.selected if self.selected >= 0 else -1) + d))
        self._select_shot(i)

    def _table_clicked(self, row, _col):
        tr = self.active_track()
        item = self.table.item(row, 0)
        if tr and item is not None:
            self._select_shot(item.data(Qt.UserRole))

    # ============================================================== refresh
    def _load_timeline(self):
        tr = self.active_track()
        if not tr:
            return
        env = self.env.get(tr.video_path)
        if env is not None:
            self.timeline.set_audio(env, self.infos[self.active_index()].duration)
            self.seekbar.set_audio(env, self.infos[self.active_index()].duration)
        self.timeline.set_bangs(self.bangs.get(tr.video_path))
        self.refresh()
        self.timeline.zoom_to_course()

    def refresh(self, render=True):
        self.commit_edit()
        tr = self.active_track()
        self.score_panel.set_project(self.project)
        if not tr:
            self.score_panel.set_tracks([], self.project.sport if self.project else "IPSC")
            return
        self.score_panel.set_tracks(self.project.tracks[:self.n_tracks()], self.project.sport)
        self.timeline.set_markers(tr.beep_time, tr.shots, tr.shot_conf, tr.stop_time, self.selected, tr.rejected,
                                  [REJECT_LABEL.get(w, "✕ ignored") for w in self._why(tr)])
        self.seekbar.set_markers(tr.beep_time, tr.sorted_shots(), tr.stop_time)
        self._update_ai_status()
        valid = tr.sorted_shots()
        self.table.setRowCount(len(valid))
        prev = tr.beep_time
        for r, s in enumerate(valid):
            i = tr.shots.index(s)
            c = tr.shot_conf[i] if i < len(tr.shot_conf) else -1
            vals = [str(r + 1), f"{s - tr.beep_time:.3f}", f"{s - prev:.3f}",
                    "–" if c < 0 else ("✓" if c >= 0.25 else "?") + f" {c:.2f}"]
            prev = s
            for col, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, i)
                self.table.setItem(r, col, it)
            if i == self.selected:
                self.table.selectRow(r)
        if self.selected < 0:
            self.table.clearSelection()
        sh = tr.shooter
        lines = []
        lines.append(f"<b>{sh.name()}</b> – beep at "
                     + (f"{tr.beep_time:.3f} s" if tr.beep_time is not None else "<span style='color:#f66'>not set</span>"))
        lines.append(f"Shots: <b>{len(valid)}</b> · Time: <b>{tr.result_time():.2f} s</b>"
                     + (" (shot timer)" if sh.official_time > 0 else "") + " · "
                     + (f"HF: <b>{tr.hit_factor():.4f}</b>" if scoring.is_hit_factor(self.project.sport) else
                      f"IDPA final: <b>{scoring.final_score(tr, 'IDPA'):.2f} s</b>")
                     + (" · cut-off set" if tr.stop_time is not None else ""))
        if sh.scored_rounds and len(valid) < sh.scored_rounds:
            lines.append(f"<span style='color:#fb3'>⚠ Fewer shots detected ({len(valid)}) than scored A+C+D+M "
                         f"({sh.scored_rounds}). Raise sensitivity or add the missing shots.</span>")
        if sh.official_time <= 0 and tr.stop_time is None and tr.beep_time is not None and valid:
            lines.append("<span style='color:#fb3'>⚠ The app doesn't know where the stage ends, so bangs up to the "
                         "end of the video can count (e.g. neighbouring bays, unloading). Enter the shot timer "
                         "time (Stage setup, or fetch it from Shoot'n Score It), or press L at your last "
                         "shot.</span>")
        if sh.official_time > 0 and valid and tr.beep_time is not None:
            last = tr.sorted_shots()[-1] - tr.beep_time if tr.sorted_shots() else tr.final_time()
            diff = sh.official_time - last
            if abs(diff) > 0.05:
                hint = ("the timer probably stopped on a later bang (e.g. a neighbouring bay) – or a shot is "
                        "missing at the end") if diff > 0 else "check the beep and the last shot"
                lines.append(f"<span style='color:#fb3'>Shot timer {sh.official_time:.2f} s, last shot here "
                             f"{last:.2f} s ({-diff:+.2f} s): {hint}.</span>")
            else:
                lines.append(f"<span style='color:#7c7'>✓ Matches the shot timer ({sh.official_time:.2f} s).</span>")
        fast = [(b, b - a_) for a_, b in zip(valid, valid[1:]) if b - a_ < self.min_split.value() / 1000]
        if fast:
            where = ", ".join(f"{b - (tr.beep_time or 0):.2f} s ({d:.2f})" for b, d in fast[:4])
            lines.append(f"<span style='color:#fb3'>⚠ Split faster than {self.min_split.value() / 1000:.2f} s at "
                         f"{where} – probably an echo, not a shot.</span>")
        if sh.rounds_fired and len(valid) != sh.rounds_fired:
            lines.append(f"<span style='color:#fb3'>{len(valid)} shots marked, {sh.rounds_fired} rounds fired.</span>")
        if tr.rejected:
            whys = self._why(tr)
            parts = [f"{whys.count(k)} {txt}" for k, txt in (("quiet", "much quieter than your shots"),
                                                               ("recoil", "loud but no gun recoil"),
                                                               ("ai", "judged not yours by the AI"),
                                                               ("count", "quieter than your counted shots"),
                                                               ("review", "marked not a shot by you"),
                                                               ("echo", "echoes / too close to a shot"))
                     if whys.count(k)]
            lines.append(f"<span style='color:#9ab'>Ignored bangs: {', '.join(parts)} "
                         "(dashed grey on the timeline). Double-click one to count it as a shot.</span>")
        weak = sum(1 for s in valid if 0 <= tr.conf_for(s) < 0.25)
        if weak:
            lines.append(f"<span style='color:#fb3'>{weak} shot(s) not visually confirmed (orange on timeline) – "
                         "check them.</span>")
        self.summary.setText("<br>".join(lines))
        if render:
            self.render()

    def _frame(self, i: int, src_t: float):
        """Frame of track i at source time src_t. Never decodes on the UI thread: while playing it
        comes from the playback decoder; otherwise the last frame is reused, or a new one is
        fetched in the background (and the view redraws when it arrives)."""
        w = self._preview_widths().get(i, 640)
        if self.playing and self.streams and self.streams.get(i) is not None:
            st = self.streams[i]
            f = st.frame_for(src_t)
            if f is not None:
                self._shown[i] = (st.last[0], f.shape[1], f)
                return f
        fps = self.infos[i].fps if i < len(self.infos) else 30.0
        have = self._shown.get(i)
        if have is not None and have[0] - 1e-4 <= src_t < have[0] + 1.0 / fps and \
                (self.playing or have[1] == w):
            return have[2]
        if not self.playing:
            self.grabber.request(i, self.project.tracks[i].video_path, src_t, w)
        if have is not None:
            return have[2]              # keep showing the previous picture until the new one arrives
        info = self.infos[i]
        h = max(2, int(w * info.height / max(1, info.width)) // 2 * 2)
        return np.zeros((h, w, 3), np.uint8)

    def _frame_ready(self, i, t, w, frame):
        if not self.project or i >= len(self.infos) or self.playing:
            return
        self._shown[i] = (t, w, frame)
        self.render()

    def _preview_cap(self) -> int:
        dpr = self.video.devicePixelRatioF() if hasattr(self.video, "devicePixelRatioF") else 1.0
        return int(min(app_settings.get().preview_max_w, max(480, self.video.width() * dpr)))

    def _preview_scale(self) -> float:
        """Final view: composite is rendered at this fraction of the export size."""
        return min(1.0, self._preview_cap() / self.composer.W)

    def _preview_widths(self):
        """Pixel width each track's frames are needed at for the current view."""
        cap = self._preview_cap()
        if self.view[0] == "edit":
            i = self.view[1]
            return {i: min(cap, self.infos[i].width)}
        scale = self._preview_scale()
        out = {}
        for i in range(self.n_tracks()):
            if self.project.mode == MODE_SBS and len(self.composer.panels) > 1:
                w = self.composer.panels[i].width() * scale
            else:
                w = self.composer.W * scale
            out[i] = max(64, min(self.infos[i].width, int(w) // 2 * 2))
        return out

    def _start_streams(self):
        self._close_streams()
        self.streams = {}
        self._stream_widths = self._preview_widths()
        if self.view[0] == "edit":
            end = None
        else:
            _, end_action, _ = self.composer.tau_range()
        for i, w in self._preview_widths().items():
            if self.view[0] == "edit":
                t0, t_end = self.pos, None
            else:
                t0 = self.composer.src_time(i, min(self.pos, end_action))
                t_end = self.composer.src_time(i, end_action) + 0.2
            self.streams[i] = FrameStream(self.project.tracks[i].video_path, max(0.0, t0), w,
                                          self.infos[i].fps, t_end=t_end)
        # wait for the first frames so the clock doesn't run ahead of the decoder
        for i, st in self.streams.items():
            src = self.pos if self.view[0] == "edit" else self.composer.src_time(i, min(self.pos, end_action))
            st.frame_for(src, wait=1.5)

    def _close_streams(self):
        if self.streams:
            for st in self.streams.values():
                st.close()
        self.streams = None
        self._paused = None

    def render(self):
        if not self.project or not self.readers:
            return
        if self.view[0] == "edit":
            i = self.view[1]
            tr = self.project.tracks[i]
            frame = self._frame(i, self.pos)
            img = compose_edit_view(tr, i, frame, self.pos, self.project, self._preview_cap())
            since = f"{self.pos - tr.beep_time:+.3f} s from beep" if tr.beep_time is not None else ""
            self.time_lbl.setText(f"{self.pos:8.3f} s  {since}")
            self.timeline.set_playhead(self.pos)
            self.seekbar.set_playhead(self.pos, (self.timeline.v0, self.timeline.v1))
        else:
            tau = self.pos
            _, end_action, _ = self.composer.tau_range()
            ta = min(tau, end_action)
            frames = [self._frame(i, self.composer.src_time(i, ta)) for i in range(len(self.readers))]
            scale = self._preview_scale()
            img = self.composer.compose(tau, frames, scale)
            self.time_lbl.setText(f"{tau:+.3f} s from beep")
            self.timeline.set_playhead(self.composer.src_time(0, tau))
            self.seekbar.set_playhead(self.composer.src_time(0, tau), (self.timeline.v0, self.timeline.v1))
        self.video.set_image(img)

    # ============================================================ playback
    def _view_changed(self, _):
        data = self.view_box.currentData()
        if not data or not self.project:
            return
        self.stop_play()
        self._close_streams()
        self._shown = {}
        src = self._active_src_time()
        old_idx = self.active_index()
        self.view = data
        self.selected = -1
        if data[0] == "edit":                 # follow the shooter being edited
            self.score_panel.set_tracks(self.project.tracks[:self.n_tracks()], self.project.sport, data[1])
        if data[0] == "final":
            self.composer = Composer(self.project, self.infos)
            start, _, _ = self.composer.tau_range()
            self.pos = start
        else:
            tr_old = self.project.tracks[old_idx]
            tr_new = self.project.tracks[data[1]]
            # keep the same moment relative to the beep when switching shooters
            if tr_old.beep_time is not None and tr_new.beep_time is not None:
                self.pos = max(0.0, src - tr_old.beep_time + tr_new.beep_time)
            else:
                self.pos = src
        self._load_timeline()

    def _range(self):
        if self.view[0] == "edit":
            return 0.0, self.infos[self.view[1]].duration
        s, _, e = self.composer.tau_range()
        return s, e

    def seek(self, pos):
        lo, hi = self._range()
        self.pos = max(lo, min(hi, pos))
        if self.playing:
            self._start_streams()
            self._play_t0, self._play_p0 = time.perf_counter(), self.pos
            self._sync_audio()
        else:
            self._close_streams()           # parked decoders are at the old position now
            self.render()

    def seek_src(self, src_t):
        if self.view[0] == "edit":
            self.seek(src_t)
        else:
            self.seek(src_t - (self.project.tracks[0].beep_time or 0))

    def _timeline_seek(self, t):
        if self._pick_last is not None:          # "click where the last shot is"
            self.seek_src(t)
            self._last_shot_marked(t)
            return
        self.seek_src(t)

    def step(self, n):
        fps = self.infos[self.active_index()].fps if self.infos else 30
        self.stop_play()
        self.seek(self.pos + n / fps)

    def goto_beep(self):
        if not self.project:
            return
        if self.view[0] == "edit":
            b = self.project.tracks[self.view[1]].beep_time
            self.seek(max(0.0, (b or 1.0) - 1.0))
        else:
            self.seek(self._range()[0])

    def toggle_play(self):
        if self.playing:
            self.stop_play()
        elif self.project:
            lo, hi = self._range()
            if self.pos >= hi - 0.05:
                self.pos = lo
            self.playing = True
            self.btn_play.setText("❚❚ Pause")
            if not (self.streams and self._paused == (self.view, self.pos)
                    and self._stream_widths == self._preview_widths()):
                self._start_streams()       # otherwise: carry on with the parked decoders
            self._play_t0, self._play_p0 = time.perf_counter(), self.pos
            self._sync_audio()
            self.timer.start()

    def stop_play(self):
        self._loop = None
        self.playing = False
        self.timer.stop()
        self.btn_play.setText("▶ Play")
        self.sound.stop()
        # keep the decoders parked at this point: pressing play again continues instantly,
        # and the paused picture is the frame already on screen (no decoding needed)
        self._paused = (self.view, self.pos) if self.streams else None

    # ------------------------------------------------ checking shots faster
    def _speed_changed(self, v):
        if self.playing:                       # keep the picture where it is at the old speed
            self.pos = self._play_p0 + (time.perf_counter() - self._play_t0) * self.speed
        self.speed = float(v)
        self.statusBar().showMessage(f"Playback speed {v * 100:g} %", 1500)
        if self.playing:                       # carry on from here at the new speed
            self._play_t0, self._play_p0 = time.perf_counter(), self.pos
            self._sync_audio()

    def change_speed(self, d):
        """d = -1 slower, +1 faster."""
        self.speed_ctl.step(d)

    def goto_bang(self, direction: int):
        """Jump to the next / previous bang in the sound (every sharp noise, not only detected shots)."""
        if not self.project:
            return
        tr = self.active_track() if self.view[0] == "edit" else self.project.tracks[0]
        bangs = self.bangs.get(tr.video_path)
        if bangs is None or not len(bangs):
            self.statusBar().showMessage("No bangs found in the sound.", 3000)
            return
        self.stop_play()
        now = self._active_src_time() if self.view[0] == "edit" else self.composer.src_time(0, self.pos)
        if direction > 0:
            nxt = bangs[bangs > now + 0.004]
            t = float(nxt[0]) if nxt.size else None
        else:
            prv = bangs[bangs < now - 0.004]
            t = float(prv[-1]) if prv.size else None
        if t is None:
            self.statusBar().showMessage("No more bangs that way.", 2000)
            return
        self.seek_src(t)
        if self.view[0] == "edit":             # land on a shot? select it so Z/X/Delete act on it
            near = [k for k, s in enumerate(tr.shots) if abs(s - t) < 0.02]
            if near:
                self._select_shot(near[0])
            elif self.selected != -1:
                self.selected = -1
                self.refresh(render=False)
        beep = tr.beep_time
        msg = f"Bang at {t:.3f} s" + (f" ({t - beep:+.3f} s from beep)" if beep is not None else "")
        self.statusBar().showMessage(msg + " – S adds it as a shot, P replays it", 4000)

    def play_around(self):
        """Replay 0.5 s either side of the selected shot (or the playhead) at the chosen speed, then return."""
        if not self.project:
            return
        centre = self.pos
        tr = self.active_track()
        if self.view[0] == "edit" and 0 <= self.selected < len(tr.shots) and abs(tr.shots[self.selected] - self.pos) < 0.05:
            centre = tr.shots[self.selected]
        self.stop_play()
        lo, hi = self._range()
        self.seek(max(lo, centre - 0.5))
        self.toggle_play()
        self._loop = (min(hi, centre + 0.5), centre)

    def _seekbar_seek(self, t):
        self.seek_src(t)

    def _seekbar_grab(self):
        self._resume_after_drag = self.playing
        if self.playing:
            self.stop_play()

    def _seekbar_release(self):
        if getattr(self, "_resume_after_drag", False):
            self._resume_after_drag = False
            self.toggle_play()

    def _sync_audio(self):
        """(Re)start the sound at the current position, from the audio already decoded."""
        if self.view[0] == "edit":
            tr = self.active_track()
            sources = [self._sound_source(tr.video_path, self.pos)]
            limit = None
        else:   # result view: every shooter's sound, mixed like the export; silent on the end screen
            tracks = self.composer.tracks()
            sources = [self._sound_source(t.video_path, self.composer.src_time(i, self.pos))
                       for i, t in enumerate(tracks)]
            limit = max(0.0, self.composer.tau_range()[1] - self.pos)
        if not any(src[0] is not None and src[0].size for src in sources):
            self.statusBar().showMessage("No sound yet: the video's audio is still being read.", 4000)
        self.sound.start(sources, limit, self.speed)
        if self.sound.error and not getattr(self, "_sound_warned", False):
            self._sound_warned = True
            box = QMessageBox(QMessageBox.Warning, "No sound",
                              f"{self.sound.error}\n\nHelp ▸ Test sound shows details.", QMessageBox.Ok, self)
            box.setModal(False)            # don't block playback
            box.setAttribute(Qt.WA_DeleteOnClose)
            box.show()

    def _tick(self):
        lo, hi = self._range()
        self.pos = self._play_p0 + (time.perf_counter() - self._play_t0) * self.speed
        if self._loop and self.pos >= self._loop[0]:          # end of a replay: back to where it started
            back = self._loop[1]
            self.stop_play()
            self.seek(back)
            return
        if self.pos >= hi:
            self.pos = hi
            self.stop_play()
        self.render()

    # =============================================================== export
    def export(self):
        if not self.project:
            return
        n = self.n_tracks()
        missing = [t.shooter.name() for t in self.project.tracks[:n] if t.beep_time is None]
        if missing:
            return QMessageBox.warning(self, "Beep missing", "Set the start beep for: " + ", ".join(missing))
        self.stop_play()
        from .export_dialog import ExportDialog
        dlg = ExportDialog(self.project, self.infos[:n], self, env=self.env)
        if not dlg.exec():
            return
        self._edit(lambda t: None, refresh=False, manual=False)      # undo point
        self.project.export = dlg.ex                                 # remember the choice
        name = "_vs_".join(t.shooter.name().replace(".", "").replace(" ", "_") for t in self.project.tracks[:n])
        base = os.path.dirname(self.project.tracks[0].video_path)
        comp = Composer(self.project, self.infos[:n])
        suffix = f"_{comp.H}p" if comp.H else ""
        f, _ = QFileDialog.getSaveFileName(self, "Export video",
                                           os.path.join(base, f"{name}_analysis{suffix}.mp4"),
                                           "MP4 video (*.mp4)")
        if not f:
            return
        pr = copy.deepcopy(self.project)

        def job(progress, cancel):
            return export_video(pr, f, progress, cancel)

        def done(path):
            QMessageBox.information(self, "Export finished", f"Saved:\n{path}")
            if app_settings.get().use_ai and app_settings.get().auto_teach:
                self.teach_ai(silent=True)       # an exported stage is a checked stage: learn from it
        self._run(job, done, "Exporting video…", cancellable=True)

    def show_help(self):
        QMessageBox.information(self, "How to use", HELP)

    def test_sound(self):
        self.stop_play()

        def wait(sec):
            end = time.perf_counter() + sec
            while time.perf_counter() < end:
                QApplication.processEvents()
                time.sleep(0.01)
        ok, report = self.sound.test_tone(wait)
        from ..learn import data_dir
        if ok:
            QMessageBox.information(self, "Test sound", f"A short tone was played through:\n{report}\n\n"
                                    "Didn't hear it? Check the volume and that this is the speaker or headset "
                                    "you use (Windows sound settings ▸ Output).")
        else:
            QMessageBox.warning(self, "Test sound", f"No sound could be played.\n\n{report}\n\n"
                                f"Details: {data_dir() / 'audio.log'}\nPlease send me that file.")

    def unsaved_reason(self) -> str:
        """Why closing now would be a risk, or "" when it would not be."""
        if not self.project:
            return ""
        if not self.project_path:
            return ("This stage has never been saved to a file. A recovery copy is kept, but it is "
                    "easy to lose track of.")
        s = getattr(self, "saver", None)
        if s is not None and s.dirty:
            return (f"There are changes to {os.path.basename(self.project_path)} that are not written "
                    "to the file yet.")
        return ""

    def confirm_close(self) -> bool:
        """Ask before throwing work away. True to go ahead and close."""
        why = self.unsaved_reason()
        if not why:
            return True
        name = self.project.stage_name or (self.project.tracks[0].shooter.name()
                                           if self.project.tracks else "this stage")
        box = QMessageBox(self)
        box.setWindowTitle("Quit without saving?")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"“{name}” is still open.")
        box.setInformativeText(why + "\n\nAnalysing a stage takes a while - saving it is cheap.")
        box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Save)
        choice = box.exec()
        if choice == QMessageBox.Cancel:
            return False
        if choice == QMessageBox.Save:
            self.save_project()
            # the user can still back out of the file dialog, and then nothing was saved
            return bool(self.project_path) and not self.saver.dirty
        return True

    def closeEvent(self, e):
        if not self.confirm_close():
            e.ignore()
            return
        self.autosave_now("force")          # whatever they chose, do not lose it silently
        self._learn_flush()
        self.stop_play()
        self._close_streams()
        self.grabber.close()
        self.sound.close()
        for w in list(self.workers):
            w.cancelled = True
            w.wait(3000)
        super().closeEvent(e)


HELP = """1. File ▸ New stage: choose HUD, Top-down or Side-by-side, pick the video(s), enter name, club,
discipline, points and A/C/D/M/NS/DQ.
2. The start beep and shots are found automatically. Green line = beep, red = shot, orange = shot that
could not be confirmed visually, grey = ignored (after the last-shot cut-off).
3. Check every shot: click a shot in the list or timeline, step frames with ← →, drag the marker or use
Z / X (±1 ms), Shift+Z / Shift+X (±10 ms), N (snap to the bang). S adds a shot at the playhead, Delete removes it.
4. The last detected shot ends the run. If something after it was picked up (other bays, steel ringing),
move the playhead past your real last shot and press L.
5. Top-down / side-by-side: go to the beep, press 'Draw box & track' and drag a box around the shooter.
6. Choose 'Final preview' to see the result, then Export video.
7. Checking shots: drag the seek bar under the video to move anywhere; . and , jump to the next / previous
bang in the sound; P replays 0.5 s around the selected shot; − and + (or [ and ]) change speed, 5–200 %; 0 = normal. Slow motion keeps the sound.
8. Correct time… (T): enter the time you know is right; mark your last shot on the timeline if asked, and the
app checks beep → last shot against it. The AI learns in the background from every stage you correct by hand,
per shooter, from both the sound and the gun's movement.
9. Export video (Ctrl+E) opens three tabs: the size and quality of the file, a trim bar for choosing exactly
what is kept and where the result screen starts, and the result screen itself - how it comes in and leaves
(fade, zoom, punch, bounce, explode, slide, wipe, spin), how long it stays, and whether the hits are shot
into the target as bullet holes - all of which can be switched off in one tick. A fourth tab sets the intro
over the tracked shooter (target lock, crosshair, scan, radar, reticle, dossier) and how the overlay along the
top of the picture arrives.
10. The Score box at the bottom of the panel edits hits, penalties, time and rounds for the shooter you are
working on, and shows the points and hit factor as you type. With two shooters, pick which one at the top of
the box. Edit ▸ Shooter info & score (Ctrl+I) has the rest: name, club, division, class, logos.
11. File ▸ Settings (Ctrl+,) holds everything else: detection defaults, the AI shot model, sound output,
export length and quality, the default overlay, saved shooters and your Shoot'n Score It account."""
