"""Everything that is decided when exporting: how big the file is, what part of the run is kept,
and how the result screen arrives, sits and leaves."""
from __future__ import annotations

import copy
import html

import numpy as np
from PySide6.QtCore import QElapsedTimer, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..i18n import tr as _tr
from .. import applog, outputs, overlays
from ..media import grab_frame, iter_frames
from ..intro import HUD_EFFECTS, MARKER_EFFECTS
from ..models import MODE_HUD
from ..overlay import EFFECTS, Composer
from .trimbar import TrimBar


def _note(text) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet("color:#9ab")
    return lbl


def _secs(value, hi=120.0, step=0.5) -> QDoubleSpinBox:
    w = QDoubleSpinBox()
    w.setRange(0.0, hi)
    w.setDecimals(1)
    w.setSingleStep(step)
    w.setSuffix(" s")
    w.setValue(value)
    return w


class _Opening(QThread):
    """Reads the first seconds of the finished clip, small, for the intro preview."""
    ready = Signal(float, list)
    WIDTH, FPS = 800, 20.0

    def __init__(self, jobs, start, length, parent):
        super().__init__(parent)
        self.jobs, self.start_at, self.length, self.stop = jobs, start, length, False

    def run(self):
        clips = []
        for path, t0, info in self.jobs:
            got = []
            t0 = max(0.0, t0)
            for _, f in iter_frames(path, t0, min(info.duration, t0 + self.length), width=self.WIDTH,
                                    fps=self.FPS, src_fps=info.fps):
                if self.stop:
                    return
                got.append(f.copy())
            clips.append(got)
        self.ready.emit(self.start_at, clips)


class ExportDialog(QDialog):
    """Edits a copy of the project's export settings; read `self.ex` after exec()."""

    def __init__(self, project, infos, parent=None, env=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Export video"))
        self.base = copy.deepcopy(project)
        self.pr = self.base                    # the same, with the overlay that the chosen format has
        self.ex = self.base.export
        self.infos = list(infos)
        self.env = env or {}
        self._loading = True
        self._backdrop = None
        self.resize(760, 720)

        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self._tab_output(), _tr("Size && quality"))
        self.tabs.addTab(self._tab_trim(), _tr("Trim"))
        self.tabs.addTab(self._tab_intro(), _tr("Intro"))
        self.tabs.addTab(self._tab_end(), _tr("Result screen"))

        self.out_lbl = QLabel()
        self.out_lbl.setStyleSheet("font-weight:bold")
        self.size_lbl = QLabel()
        self.size_lbl.setWordWrap(True)
        lay.addWidget(self.out_lbl)
        lay.addWidget(self.size_lbl)

        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = bb.addButton(_tr("Choose file and export…"), QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._draw_preview)

        # the intro, playing round and round while its tab is open
        self._opening, self._opening_at, self._loader = [], None, None
        self._clock = QElapsedTimer()
        self._intro_timer = QTimer(self)
        self._intro_timer.setInterval(33)
        self._intro_timer.timeout.connect(self._intro_frame)
        self.tabs.currentChanged.connect(self._intro_tab)

        self._from_settings()
        self._loading = False
        for w in (self.height, self.fps, self.mode, self.quality):
            w.currentIndexChanged.connect(self._changed)
        self.target.valueChanged.connect(self._changed)
        self.preset.currentIndexChanged.connect(self._preset_chosen)
        for w in (self.in_eff, self.out_eff):
            w.currentIndexChanged.connect(self._end_changed)
        for w in (self.in_ms, self.out_ms, self.hold, self.holes_ms):
            w.valueChanged.connect(self._end_changed)
        self.holes.toggled.connect(self._end_changed)
        self.animate.toggled.connect(self._end_changed)
        self.end_show.toggled.connect(self._end_changed)
        for w in (self.marker_eff, self.hud_eff):
            w.currentIndexChanged.connect(self._end_changed)
        self.intro_ms.valueChanged.connect(self._end_changed)
        self.splits_anim.toggled.connect(self._end_changed)
        self.trim.trimChanged.connect(self._trim_dragged)
        for w in (self.t_start, self.t_end):
            w.valueChanged.connect(self._trim_typed)
        self._refresh()

    # ---------------------------------------------------------------- tabs
    def _tab_output(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        f = QFormLayout()
        self.preset = QComboBox()
        for p in outputs.PRESETS:
            self.preset.addItem(p.name, p.key)
        f.addRow(_tr("For"), self.preset)
        self.preset_note = _note("")
        f.addRow("", self.preset_note)
        self.overlay_note = _note("")
        f.addRow("", self.overlay_note)
        self.height = QComboBox()
        for h, lab in outputs.HEIGHTS:
            self.height.addItem(lab, h)
        self.height.setToolTip(_tr("Videos are never enlarged: a 1080p stage video stays 1080p even if you "
                               "pick 4K here."))
        f.addRow(_tr("Resolution"), self.height)
        self.fps = QComboBox()
        for v, lab in outputs.FPS_CHOICES:
            self.fps.addItem(lab, v)
        f.addRow(_tr("Frame rate"), self.fps)
        self.mode = QComboBox()
        self.mode.addItem(_tr("Quality – the file is as big as it needs to be"), outputs.MODE_QUALITY)
        self.mode.addItem(_tr("File size – aim at a number of megabytes"), outputs.MODE_SIZE)
        f.addRow(_tr("Decide size by"), self.mode)
        self.quality = QComboBox()
        for crf, lab in outputs.QUALITIES:
            self.quality.addItem(lab, crf)
        f.addRow(_tr("Quality"), self.quality)
        self.target = QDoubleSpinBox()
        self.target.setRange(1.0, 4000.0)
        self.target.setDecimals(1)
        self.target.setSuffix(_tr(" MB"))
        f.addRow(_tr("Target size"), self.target)
        self.q_label = f.labelForField(self.quality)
        self.t_label = f.labelForField(self.target)
        lay.addLayout(f)
        lay.addStretch(1)
        return w

    def _tab_trim(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_note(_tr("Drag the handles to choose exactly what is kept. The green line is the start "
                            "beep and the red ticks are the shots. The result screen follows the right "
                            "handle, so that handle is also where it starts.")))
        self.trim = TrimBar()
        lay.addWidget(self.trim)
        f = QFormLayout()
        self.t_start = QDoubleSpinBox()
        self.t_start.setRange(-3600, 3600)
        self.t_start.setDecimals(2)
        self.t_start.setSuffix(" s")
        self.t_start.setToolTip(_tr("Where the video starts, counted from the beep. Negative is before the beep."))
        self.t_end = QDoubleSpinBox()
        self.t_end.setRange(-3600, 3600)
        self.t_end.setDecimals(2)
        self.t_end.setSuffix(" s")
        self.t_end.setToolTip(_tr("Where the action stops and the result screen takes over, counted from the beep."))
        f.addRow(_tr("Video starts at"), self.t_start)
        f.addRow(_tr("Action ends at"), self.t_end)
        lay.addLayout(f)
        row = QHBoxLayout()
        b = QPushButton(_tr("Back to automatic"))
        b.setToolTip(_tr("Use the lead-in and lead-out from Settings again"))
        b.clicked.connect(self._reset_trim)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.trim_note = _note("")
        lay.addWidget(self.trim_note)
        lay.addStretch(1)
        return w

    def _tab_intro(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_note(_tr("How the overlay arrives at the start of the clip. It plays over the lead-in, "
                            "before the beep, when there is room for it.")))
        f = QFormLayout()
        self.marker_eff = QComboBox()
        for k, lab in MARKER_EFFECTS:
            self.marker_eff.addItem(lab, k)
        self.marker_eff.setToolTip(_tr("Drawn over the tracked shooter in top-down and side-by-side clips"))
        f.addRow(_tr("Over the shooter"), self.marker_eff)
        self.hud_eff = QComboBox()
        for k, lab in HUD_EFFECTS:
            self.hud_eff.addItem(lab, k)
        self.hud_eff.setToolTip(_tr("How the name, club, division and the rest of the top of the overlay arrive"))
        f.addRow(_tr("Overlay along the top"), self.hud_eff)
        self.intro_ms = QSpinBox()
        self.intro_ms.setRange(0, 8000)
        self.intro_ms.setSingleStep(100)
        self.intro_ms.setSuffix(" ms")
        f.addRow(_tr("…over"), self.intro_ms)
        self.splits_anim = QCheckBox(_tr("Animate each new split as it joins the list"))
        self.splits_anim.setToolTip(_tr("Uses the same effect as the overlay above, in miniature"))
        f.addRow(self.splits_anim)
        lay.addLayout(f)
        self.intro_note = _note("")
        lay.addWidget(self.intro_note)
        self.intro_view = QLabel(_tr("Loading the start of the clip…"))
        self.intro_view.setAlignment(Qt.AlignCenter)
        self.intro_view.setMinimumHeight(300)
        self.intro_view.setStyleSheet("background:#0e1014; border:1px solid #2a2f38")
        lay.addWidget(self.intro_view, 1)
        self.intro_tab = w
        return w

    def _tab_end(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.end_show = QCheckBox(_tr("End with a result screen"))
        self.end_show.setToolTip(_tr("Off: the clip ends with the run. What the screen looks like is set in Customize overlay."))
        lay.addWidget(self.end_show)
        self.animate = QCheckBox(_tr("Animate the result screen"))
        self.animate.setToolTip(_tr("Off: the result screen simply appears, sits there and the clip ends - "
                                "no effects, no bullet holes"))
        lay.addWidget(self.animate)
        f = QFormLayout()
        self.in_eff = QComboBox()
        self.out_eff = QComboBox()
        for k, lab in EFFECTS:
            self.in_eff.addItem(lab, k)
            self.out_eff.addItem(lab, k)
        self.in_ms = QSpinBox()
        self.in_ms.setRange(0, 5000)
        self.in_ms.setSingleStep(100)
        self.in_ms.setSuffix(" ms")
        self.out_ms = QSpinBox()
        self.out_ms.setRange(0, 5000)
        self.out_ms.setSingleStep(100)
        self.out_ms.setSuffix(" ms")
        self.hold = _secs(4.5)
        self.hold.setToolTip(_tr("How long the result screen stays fully visible"))
        f.addRow(_tr("Comes in with"), self.in_eff)
        f.addRow(_tr("…over"), self.in_ms)
        f.addRow(_tr("Stays visible"), self.hold)
        f.addRow(_tr("Leaves with"), self.out_eff)
        f.addRow(_tr("…over"), self.out_ms)
        self.holes = QCheckBox(_tr("Shoot the hits into the target as bullet holes"))
        self.holes.setToolTip(_tr("Each hit is punched through the matching zone in turn, and the counts "
                              "climb as they land"))
        f.addRow(self.holes)
        self.holes_ms = QSpinBox()
        self.holes_ms.setRange(0, 20000)
        self.holes_ms.setSingleStep(200)
        self.holes_ms.setSuffix(" ms")
        self.holes_ms.setToolTip(_tr("How long all the hits take to land, once the screen is up"))
        f.addRow(_tr("…all landed after"), self.holes_ms)
        lay.addLayout(f)
        self.end_note = _note("")
        lay.addWidget(self.end_note)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(210)
        self.preview.setStyleSheet("background:#0e1014; border:1px solid #2a2f38")
        lay.addWidget(self.preview, 1)
        return w

    # ---------------------------------------------------------------- state
    def _from_settings(self):
        ex = self.ex
        self.height.setCurrentIndex(max(0, self.height.findData(ex.max_height)))
        self.fps.setCurrentIndex(max(0, self.fps.findData(ex.max_fps)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(ex.size_mode)))
        self.quality.setCurrentIndex(max(0, self.quality.findData(ex.crf)))
        self.target.setValue(ex.target_mb)
        self.preset.setCurrentIndex(max(0, self.preset.findData(
            outputs.match(ex.max_height, ex.size_mode, ex.crf, ex.target_mb, ex.max_fps))))
        self.in_eff.setCurrentIndex(max(0, self.in_eff.findData(ex.end_in)))
        self.out_eff.setCurrentIndex(max(0, self.out_eff.findData(ex.end_out)))
        self.in_ms.setValue(ex.end_in_ms)
        self.out_ms.setValue(ex.end_out_ms)
        self.hold.setValue(ex.end_hold)
        self.holes.setChecked(ex.holes)
        self.holes_ms.setValue(ex.holes_ms)
        self.animate.setChecked(getattr(ex, "end_animate", True))
        self.end_show.setChecked(ex.end_show)
        self.marker_eff.setCurrentIndex(max(0, self.marker_eff.findData(ex.intro_marker)))
        self.hud_eff.setCurrentIndex(max(0, self.hud_eff.findData(ex.intro_hud)))
        self.intro_ms.setValue(ex.intro_ms)
        self.splits_anim.setChecked(ex.splits_anim)
        self._load_trim()

    def _load_trim(self):
        comp = Composer(self.pr, self.infos)
        lo, hi = comp.limits()
        start, end, _ = comp.tau_range()
        tr = self.pr.tracks[0]
        self.trim.set_stage(lo, hi, start, end, self.env.get(tr.video_path), tr.beep_time or 0.0,
                            tr.sorted_shots(), self.ex.end_total())
        for w, v in ((self.t_start, start), (self.t_end, end)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.t_start.setRange(lo, hi - 0.2)
        self.t_end.setRange(lo + 0.2, hi)

    def _preset_chosen(self, _):
        key = self.preset.currentData()
        if self._loading or key == outputs.CUSTOM:
            self._refresh()
            return
        p = outputs.by_key(key)
        self._loading = True
        self.height.setCurrentIndex(max(0, self.height.findData(p.height)))
        self.fps.setCurrentIndex(max(0, self.fps.findData(p.max_fps)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(p.mode)))
        self.quality.setCurrentIndex(max(0, self.quality.findData(p.crf)))
        self.target.setValue(p.target_mb)
        self._loading = False
        self._refresh()

    def _changed(self, *_):
        if self._loading:
            return
        key = outputs.match(self.height.currentData(), self.mode.currentData(),
                            self.quality.currentData(), self.target.value(), self.fps.currentData())
        self._loading = True
        self.preset.setCurrentIndex(max(0, self.preset.findData(key)))
        self._loading = False
        self._refresh()

    def _end_changed(self, *_):
        if self._loading:
            return
        self._refresh()
        self._preview_timer.start()

    def _trim_dragged(self, a, b):
        self._loading = True
        self.t_start.setValue(a)
        self.t_end.setValue(b)
        self._loading = False
        self.ex.trim_in, self.ex.trim_out = a, b
        self._refresh()

    def _trim_typed(self, *_):
        if self._loading:
            return
        a, b = self.t_start.value(), min(self.t_end.value(), self.trim.hi)
        if b <= a + 0.2:
            b = a + 0.2
        self.ex.trim_in, self.ex.trim_out = a, b
        self.trim.start, self.trim.end = a, b
        self.trim.ensure_visible(a, b)
        self.trim.update()
        self._refresh()

    def _reset_trim(self):
        self.ex.trim_in = self.ex.trim_out = None
        self._loading = True
        self._load_trim()
        self._loading = False
        self._refresh()

    def _apply(self):
        ex = self.ex
        ex.max_height = self.height.currentData()
        ex.max_fps = self.fps.currentData()
        ex.size_mode = self.mode.currentData()
        ex.crf = self.quality.currentData()
        ex.target_mb = float(self.target.value())
        ex.preset = self.preset.currentData()
        # aspect rides with the preset: it changes the shape of the output, not a quality knob, so
        # there is no separate control for it
        ex.aspect = next((p.aspect for p in outputs.PRESETS if p.key == ex.preset), "")
        ex.end_in = self.in_eff.currentData()
        ex.end_out = self.out_eff.currentData()
        ex.end_in_ms = int(self.in_ms.value())
        ex.end_out_ms = int(self.out_ms.value())
        ex.end_hold = float(self.hold.value())
        ex.holes = self.holes.isChecked()
        ex.holes_ms = int(self.holes_ms.value())
        ex.end_animate = self.animate.isChecked()
        ex.end_show = self.end_show.isChecked()
        ex.intro_marker = self.marker_eff.currentData()
        ex.intro_hud = self.hud_eff.currentData()
        ex.intro_ms = int(self.intro_ms.value())
        ex.splits_anim = self.splits_anim.isChecked()
        ex.end_screen = ex.end_total()

    # -------------------------------------------------------------- display
    def _refresh(self):
        self._apply()
        self.pr = overlays.for_export(self.base)
        how, f = overlays.which(self.base)
        self.overlay_note.setText(_tr("Overlay: {0}", _tr("made for this format in the stage") if how == "own" else
                                      _tr("<b>{0}</b> from the shooter's folder", html.escape(f.path.name)) if how == "folder" else
                                      _tr("the stage's own")))
        size_mode = self.ex.size_mode == outputs.MODE_SIZE
        self.quality.setVisible(not size_mode)
        self.target.setVisible(size_mode)
        if self.q_label:
            self.q_label.setVisible(not size_mode)
        if self.t_label:
            self.t_label.setVisible(size_mode)
        shown = Composer(self.pr, self.infos).has_end()
        self.animate.setEnabled(shown)
        self.hold.setEnabled(shown)
        on = shown and self.animate.isChecked()
        for wd in (self.in_eff, self.out_eff, self.in_ms, self.out_ms, self.holes, self.holes_ms):
            wd.setEnabled(on)
        self.holes_ms.setEnabled(on and self.holes.isChecked())
        hud_mode = self.pr.mode == MODE_HUD
        self.marker_eff.setEnabled(not hud_mode)
        lead = max(0.0, -Composer(self.pr, self.infos).tau_range()[0])
        want = self.ex.intro_ms / 1000.0
        self.intro_note.setText(
            (_tr("The shooter intro is for top-down and side-by-side clips; this stage is a HUD clip, so only "
             "the overlay along the top is animated.<br>") if hud_mode else "")
            + (_tr("There is <b>{0:.1f} s</b> of lead-in before the beep, so the intro finishes before the beep.", lead)
               if want <= lead else
               _tr("There is <b>{0:.1f} s</b> of lead-in before the beep, so the intro finishes about {1:.1f} s "
                   "after the beep.", lead, want - lead))
            + ("" if want <= lead else _tr(" Trim a longer lead-in, or shorten the intro, to have it done by "
                                       "the start signal.")))
        self.preset_note.setText(outputs.by_key(self.preset.currentData()).note)
        self.trim.set_end_screen(self.ex.end_total() if shown else 0.0)
        try:
            comp = Composer(self.pr, self.infos)
            start, end_action, end_all = comp.tau_range()
            duration = max(0.1, end_all - start)
            src_fps = self.infos[0].fps
            fps = min(src_fps, self.ex.max_fps) if self.ex.max_fps else src_fps
            W, H = comp.W, comp.H
        except Exception:  # noqa: BLE001
            applog.quiet("the size of the export couldn't be worked out")
            self.out_lbl.setText("")
            self.size_lbl.setText("")
            return
        i0 = self.infos[0]
        src_kbps = outputs.source_kbps(i0.path, max(0.1, i0.frames / max(1.0, i0.fps)))
        lo, hi = outputs.estimate_range(self.ex.size_mode, self.ex.crf, self.ex.target_mb, W, H, fps,
                                        duration, True, src_kbps, i0.width * i0.height)
        same = _tr("  (same as the source)") if (W, H) == (i0.width, i0.height) else ""
        self.out_lbl.setText(_tr("{0} × {1} at {2:g} fps · {3:.1f} s  ({4:.1f} s of video + {5:.1f} s result "
                                 "screen){6}", W, H, fps, duration,
                                 end_action - start, end_all - end_action, same))
        tail = (_tr("The quality is whatever fits in that size.") if size_mode
                else _tr("Busy footage (dust, foliage, smoke) lands at the high end."))
        self.size_lbl.setText((_tr("Expected file: {0}. {1}") if size_mode else _tr("Expected file: roughly {0}. {1}")).format(
            outputs.describe_size(self.ex.size_mode, lo, hi), tail))
        auto_a, auto_b = comp.auto_range()
        trimmed = self.ex.trim_in is not None or self.ex.trim_out is not None
        self.trim_note.setText(
            _tr("Trimmed by hand. Automatic would be {0:+.2f} s to {1:+.2f} s.", auto_a, auto_b) if trimmed
            else _tr("Automatic: the lead-in and lead-out from Settings ▸ Export."))
        self.end_note.setText(_tr("Result screen runs for <b>{0:.1f} s</b> in total ({1:.1f} s in + {2:.1f} "
                                  "s visible + {3:.1f} s out).", self.ex.end_total(),
                                  self.ex.end_in_ms / 1000, self.ex.end_hold, self.ex.end_out_ms / 1000))
        if self.preview.isVisible():
            self._preview_timer.start()
        self._intro_tab()

    # -------------------------------------------------------- intro preview
    def _intro_tab(self, *_):
        """Play the intro while its tab is showing, from the start again after every change."""
        if self.tabs.currentWidget() is not self.intro_tab:
            self._intro_timer.stop()
            return
        try:
            self._intro_comp = Composer(self.pr, self.infos)
            start = self._intro_comp.tau_range()[0]
        except Exception:  # noqa: BLE001
            applog.quiet("the intro couldn't be previewed")
            self.intro_view.setText(_tr("(no preview)"))
            return
        need = self.ex.intro_ms / 1000.0 + 1.0
        have = len(self._opening[0]) / _Opening.FPS if self._opening and self._opening[0] else 0.0
        if self._opening_at != (round(start, 2),) or have < need - 0.2 and have < 8.9:
            if self._loader is None or self._loader.isFinished() or self._loader.start_at != start:
                self._stop_loading()
                jobs = [(t.video_path, self._intro_comp.src_time(i, start), info)
                        for i, (t, info) in enumerate(zip(self._intro_comp.tracks(), self.infos))]
                self._loader = _Opening(jobs, start, min(9.0, max(3.0, need)), self)
                self._loader.ready.connect(self._opening_ready)
                self._loader.start()
        self._clock.start()
        self._intro_timer.start()

    def _opening_ready(self, start, clips):
        self._opening, self._opening_at = clips, (round(start, 2),)
        self._clock.start()

    def _intro_frame(self):
        if not self._opening or not all(self._opening):
            return
        length = self.ex.intro_ms / 1000.0 + 1.0            # and a moment to look at it in place
        t = (self._clock.elapsed() / 1000.0) % (length + 0.3)
        frames = [c[min(len(c) - 1, int(t * _Opening.FPS))] for c in self._opening]
        try:
            comp = self._intro_comp
            img = comp.compose(self._opening_at[0] + min(t, length), frames,
                               scale=min(1.0, _Opening.WIDTH / max(1, comp.W)))
            self.intro_view.setPixmap(QPixmap.fromImage(img).scaled(
                self.intro_view.width() - 8, self.intro_view.height() - 8, Qt.KeepAspectRatio,
                Qt.SmoothTransformation))
        except Exception:  # noqa: BLE001 – the preview is a nicety, never a reason to fail
            applog.quiet("the intro couldn't be previewed")
            self._intro_timer.stop()
            self.intro_view.setText(_tr("(no preview)"))

    def _stop_loading(self):
        if self._loader is not None and self._loader.isRunning():
            self._loader.stop = True
            self._loader.wait(5000)

    def done(self, result):
        self._intro_timer.stop()
        self._stop_loading()
        super().done(result)

    def _draw_preview(self):
        """One frame of the result screen, as it looks once everything has landed."""
        try:
            comp = Composer(self.pr, self.infos)
            _, end_action, _ = comp.tau_range()
            if not comp.has_end():
                self.preview.setText(_tr("The clip ends with the run"))
                return
            W, H = comp.W, comp.H
            scale = min(1.0, 420.0 / max(1, W))
            if self._backdrop is None:
                tr = self.pr.tracks[0]
                t = (tr.beep_time or 0.0) + end_action
                f = grab_frame(tr.video_path, max(0.0, t), 480)
                self._backdrop = f if f is not None else np.full((H, W, 3), 30, np.uint8)
            frames = [self._backdrop] * len(comp.tracks())
            tau = end_action + self.ex.end_in_ms / 1000.0 + max(0.0, self.ex.end_hold) * 0.9
            img = comp.compose(tau, frames, scale=scale, force_end=True)
            self.preview.setPixmap(QPixmap.fromImage(img).scaled(
                self.preview.width() - 8, self.preview.height() - 8, Qt.KeepAspectRatio,
                Qt.SmoothTransformation))
        except Exception:  # noqa: BLE001 – the preview is a nicety, never a reason to fail
            applog.quiet("the end screen couldn't be previewed")
            self.preview.setText(_tr("(no preview)"))
