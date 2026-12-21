"""Chosen just before exporting: how big the video should be, in pixels and in megabytes."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QVBoxLayout)

from .. import outputs
from ..media import probe
from ..overlay import Composer


class ExportDialog(QDialog):
    """Edits a copy of the project's export settings; read `self.ex` after exec()."""

    def __init__(self, project, infos, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export video")
        self.pr = copy.deepcopy(project)
        self.ex = self.pr.export
        self.infos = list(infos)
        self._loading = True
        lay = QVBoxLayout(self)
        f = QFormLayout()

        self.preset = QComboBox()
        for p in outputs.PRESETS:
            self.preset.addItem(p.name, p.key)
        f.addRow("For", self.preset)
        self.preset_note = QLabel()
        self.preset_note.setWordWrap(True)
        self.preset_note.setStyleSheet("color:#9ab")
        f.addRow("", self.preset_note)

        self.height = QComboBox()
        for h, lab in outputs.HEIGHTS:
            self.height.addItem(lab, h)
        self.height.setToolTip("Videos are never enlarged: a 1080p stage video stays 1080p even if you "
                               "pick 4K here.")
        f.addRow("Resolution", self.height)

        self.fps = QComboBox()
        for v, lab in outputs.FPS_CHOICES:
            self.fps.addItem(lab, v)
        f.addRow("Frame rate", self.fps)

        self.mode = QComboBox()
        self.mode.addItem("Quality – the file is as big as it needs to be", outputs.MODE_QUALITY)
        self.mode.addItem("File size – aim at a number of megabytes", outputs.MODE_SIZE)
        f.addRow("Decide size by", self.mode)

        self.quality = QComboBox()
        for crf, lab in outputs.QUALITIES:
            self.quality.addItem(lab, crf)
        f.addRow("Quality", self.quality)

        self.target = QDoubleSpinBox()
        self.target.setRange(1.0, 4000.0)
        self.target.setDecimals(1)
        self.target.setSingleStep(1.0)
        self.target.setSuffix(" MB")
        f.addRow("Target size", self.target)
        self.q_label = f.labelForField(self.quality)
        self.t_label = f.labelForField(self.target)
        lay.addLayout(f)

        self.out_lbl = QLabel()
        self.out_lbl.setStyleSheet("font-weight:bold")
        self.size_lbl = QLabel()
        self.size_lbl.setWordWrap(True)
        lay.addWidget(self.out_lbl)
        lay.addWidget(self.size_lbl)
        lay.addStretch(1)

        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = bb.addButton("Choose file and export…", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self._from_settings()
        self._loading = False
        for w in (self.height, self.fps, self.mode, self.quality):
            w.currentIndexChanged.connect(self._changed)
        self.target.valueChanged.connect(self._changed)
        self.preset.currentIndexChanged.connect(self._preset_chosen)
        self._refresh()

    # -------------------------------------------------------------------- state
    def _from_settings(self):
        ex = self.ex
        self.height.setCurrentIndex(max(0, self.height.findData(ex.max_height)))
        self.fps.setCurrentIndex(max(0, self.fps.findData(ex.max_fps)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(ex.size_mode)))
        self.quality.setCurrentIndex(max(0, self.quality.findData(ex.crf)))
        self.target.setValue(ex.target_mb)
        key = outputs.match(ex.max_height, ex.size_mode, ex.crf, ex.target_mb, ex.max_fps)
        self.preset.setCurrentIndex(max(0, self.preset.findData(key)))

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

    def _apply(self):
        ex = self.ex
        ex.max_height = self.height.currentData()
        ex.max_fps = self.fps.currentData()
        ex.size_mode = self.mode.currentData()
        ex.crf = self.quality.currentData()
        ex.target_mb = float(self.target.value())
        ex.preset = self.preset.currentData()

    # -------------------------------------------------------------------- display
    def _refresh(self):
        self._apply()
        size_mode = self.ex.size_mode == outputs.MODE_SIZE
        for w, lbl in ((self.quality, self.q_label), (self.target, self.t_label)):
            w.setVisible(not size_mode if w is self.quality else size_mode)
            if lbl:
                lbl.setVisible(w.isVisible())
        self.preset_note.setText(outputs.by_key(self.preset.currentData()).note)
        try:
            comp = Composer(self.pr, self.infos)
            start, _, end_all = comp.tau_range()
            duration = max(0.1, end_all - start)
            src_fps = self.infos[0].fps
            fps = min(src_fps, self.ex.max_fps) if self.ex.max_fps else src_fps
            W, H = comp.W, comp.H
        except Exception:  # noqa: BLE001
            self.out_lbl.setText("")
            self.size_lbl.setText("")
            return
        i0 = self.infos[0]
        src_kbps = outputs.source_kbps(i0.path, max(0.1, i0.frames / max(1.0, i0.fps)))
        lo, hi = outputs.estimate_range(self.ex.size_mode, self.ex.crf, self.ex.target_mb, W, H, fps,
                                        duration, True, src_kbps, i0.width * i0.height)
        same = "" if (W, H) != (i0.width, i0.height) else "  (same as the source)"
        self.out_lbl.setText(f"{W} × {H} at {fps:g} fps · {duration:.1f} s{same}")
        if size_mode:
            self.size_lbl.setText(f"Expected file: {outputs.describe_size(self.ex.size_mode, lo, hi)}. "
                                  "The quality is whatever fits in that size.")
        else:
            self.size_lbl.setText(f"Expected file: roughly {outputs.describe_size(self.ex.size_mode, lo, hi)}. "
                                  "Busy footage (dust, foliage, smoke) lands at the high end.")
