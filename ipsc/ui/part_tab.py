"""The match window's tab for one part of the film: its transition, the card that introduces it, its result screen."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ..i18n import N_, tr as _tr
from ..intro_card import IMAGE_ANIMS, TEXT_ANIMS
from ..match import KIND_STAGE
from ..transitions import DIRECTIONS, EASES, KINDS, USES, Join

BACKS = [("first", _tr("Its first picture, blurred")), ("", _tr("A picture of your own")), ("none", _tr("Dark"))]


def _num(lo, hi, suffix, step, dec=0, width=92):
    sp = QDoubleSpinBox()
    sp.setRange(lo, hi)
    sp.setDecimals(dec)
    sp.setSingleStep(step)
    sp.setSuffix(suffix)
    sp.setMaximumWidth(width)
    return sp


def _combo(items):
    c = QComboBox()
    for k, lab in items:
        c.addItem(lab, k)
    return c


def _row(*widgets):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        h.addWidget(QLabel(x) if isinstance(x, str) else x, 1 if isinstance(x, QLineEdit) else 0)
    h.addStretch(1)
    return w


class JoinEdit(QWidget):
    """All there is to set about one transition. Only what means something for the chosen kind is shown."""
    changed = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        from .overlay_editor import ColorButton
        self._loading = False
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.kind = _combo(KINDS)
        self.ms = _num(50, 5000, " ms", 50)
        self.ms.setToolTip(_tr("How long it takes. The clips keep their lengths: half of it is before the cut and half after."))
        self.size = _num(5, 300, " %", 5)
        self.size.setToolTip(_tr("How far it moves, zooms or blurs, or how soft the edge is."))
        self.alpha = _num(0, 100, " %", 5)
        self.alpha.setToolTip(_tr("How solid the new picture is from the start, or how much of the colour there is."))
        self.way = _combo(DIRECTIONS)
        self.ease = _combo(EASES)
        self.color = ColorButton("#000000")
        self.sound = QCheckBox(_tr("Fade the sound"))
        self.labels = {}
        h.addWidget(self.kind)
        h.addWidget(self.ms)
        for key, text, w in (("size", _tr("Size"), self.size), ("alpha", _tr("Opacity"), self.alpha), ("direction", "", self.way),
                             ("color", _tr("Colour"), self.color)):
            self.labels[key] = QLabel(text)
            h.addWidget(self.labels[key])
            h.addWidget(w)
        h.addWidget(self.ease)
        h.addWidget(self.sound)
        h.addStretch(1)
        self.parts = {"size": self.size, "alpha": self.alpha, "direction": self.way, "color": self.color}
        self.kind.currentIndexChanged.connect(lambda _i: self._say("kind", self.kind.currentData()))
        self.ms.valueChanged.connect(lambda v: self._say("ms", int(v)))
        self.size.valueChanged.connect(lambda v: self._say("size", v / 100.0))
        self.alpha.valueChanged.connect(lambda v: self._say("alpha", v / 100.0))
        self.way.currentIndexChanged.connect(lambda _i: self._say("direction", self.way.currentData()))
        self.ease.currentIndexChanged.connect(lambda _i: self._say("ease", self.ease.currentData()))
        self.color.changed.connect(lambda v: self._say("color", v))
        self.sound.toggled.connect(lambda v: self._say("sound", bool(v)))
        self.load(Join())

    def _say(self, key, value):
        self._show()
        if not self._loading:
            self.changed.emit(key, value)

    def _show(self):
        kind = self.kind.currentData()
        for key, w in self.parts.items():
            w.setVisible(key in USES[kind])
            self.labels[key].setVisible(key in USES[kind])
        for w in (self.ms, self.ease, self.sound):
            w.setVisible(kind != "none")

    def load(self, j: Join):
        self._loading = True
        self.kind.setCurrentIndex(max(0, self.kind.findData(j.kind)))
        self.ms.setValue(j.ms)
        self.size.setValue(j.size * 100)
        self.alpha.setValue(j.alpha * 100)
        self.way.setCurrentIndex(max(0, self.way.findData(j.direction)))
        self.ease.setCurrentIndex(max(0, self.ease.findData(j.ease)))
        self.color.set(j.color)
        self.sound.setChecked(j.sound)
        self._loading = False
        self._show()


class PartTab(QScrollArea):
    """For whichever row is chosen. Changes go through the window, so they can be undone and are saved."""

    def __init__(self, window):
        super().__init__()
        self.win = window
        self.entry = None
        self._loading = False
        self.setWidgetResizable(True)
        box = QWidget()
        v = QVBoxLayout(box)
        self.who = QLabel()
        v.addWidget(self.who)

        g = QGroupBox(_tr("Transition into it"))
        f = QVBoxLayout(g)
        self.join = JoinEdit()
        self.join.changed.connect(lambda k, x: self._set("join", k, x))
        f.addWidget(self.join)
        play = QPushButton(_tr("Play it"))
        play.clicked.connect(self.play)
        every = QPushButton(_tr("Use for all of them"))
        every.setToolTip(_tr("Give every clip and stage in the match this transition"))
        every.clicked.connect(lambda: self._everywhere("join"))
        f.addWidget(_row(play, every))
        v.addWidget(g)
        self.join_box = g

        g = QGroupBox(_tr("A card that introduces it"))
        g.setCheckable(True)
        g.toggled.connect(lambda on: self._set("card", "enabled", bool(on)))
        self.card_box = g
        f = QFormLayout(g)
        self.title, self.sub = QLineEdit(), QLineEdit()
        tip = _tr("You can write these, and they are filled in for each stage:\n{0}",
                  "{stage}  {number}  {name}  {match}  {club}  {date}  {rounds}  {shooter}  {division}")
        for w in (self.title, self.sub):
            w.setToolTip(tip)
        self.title_size, self.sub_size = _num(20, 400, " %", 5), _num(20, 400, " %", 5)
        self.title_y, self.sub_y = _num(0, 100, " %", 1), _num(0, 100, " %", 1)
        self.title.editingFinished.connect(lambda: self._set("card", "title", self.title.text()))
        self.sub.editingFinished.connect(lambda: self._set("card", "subtitle", self.sub.text()))
        f.addRow(_tr("Title"), _row(self.title, _tr("Size"), self.title_size, "Y", self.title_y))
        f.addRow(_tr("Subtitle"), _row(self.sub, _tr("Size"), self.sub_size, "Y", self.sub_y))
        self.secs, self.anim, self.anim_ms = _num(0.5, 30, " s", 0.5, 1), _combo(TEXT_ANIMS), _num(50, 4000, " ms", 50)
        f.addRow(_tr("On screen"), _row(self.secs, _tr("  Animation"), self.anim, self.anim_ms))
        self.back, self.pick = _combo(BACKS), QPushButton(_tr("Choose…"))
        self.pick.clicked.connect(self._pick)
        self.motion, self.dim = _combo(IMAGE_ANIMS), _num(0, 100, " %", 5)
        self.picture = QLabel()
        f.addRow(_tr("Background"), _row(self.back, self.pick, self.picture, _tr("  Motion"), self.motion, _tr("  Darken"), self.dim))
        for w, key, k in ((self.title_size, "title_size", 100), (self.sub_size, "sub_size", 100), (self.title_y, "title_y", 100),
                          (self.sub_y, "sub_y", 100), (self.secs, "seconds", 1), (self.dim, "image_dim", 100)):
            w.valueChanged.connect(lambda x, key=key, k=k: self._set("card", key, x / k))
        self.anim_ms.valueChanged.connect(lambda x: self._set("card", "anim_ms", int(x)))
        self.anim.currentIndexChanged.connect(lambda _i: self._set("card", "text_anim", self.anim.currentData()))
        self.motion.currentIndexChanged.connect(lambda _i: self._set("card", "image_anim", self.motion.currentData()))
        self.back.currentIndexChanged.connect(lambda _i: self._set("card", "image_from", self.back.currentData()))
        self.card_join = JoinEdit()
        self.card_join.changed.connect(lambda k, x: self._set("card_join", k, x))
        f.addRow(_tr("Then into it"), self.card_join)
        every = QPushButton(_tr("Use for every stage"))
        every.setToolTip(_tr("Introduce every stage in the match this way"))
        every.clicked.connect(lambda: self._everywhere("card"))
        f.addRow("", _row(every))
        v.addWidget(g)

        self.result_row = QGroupBox(_tr("Result screen"))
        f = QVBoxLayout(self.result_row)
        self.result = _combo([("", _tr("As the stage has it")), ("none", _tr("Leave it out of this film"))])
        self.result.currentIndexChanged.connect(lambda _i: self._set("", "result", self.result.currentData()))
        every = QPushButton(_tr("Use for every stage"))
        every.clicked.connect(lambda: self._everywhere("result"))
        f.addWidget(_row(self.result, every))
        how = QLabel(_tr("<small>What it looks like is set in the stage: <b>Customize overlay ▸ End screen</b>.</small>"))
        f.addWidget(how)
        v.addWidget(self.result_row)

        g = QGroupBox(_tr("How the film ends"))
        f = QVBoxLayout(g)
        self.closing = JoinEdit()
        self.closing.changed.connect(lambda k, x: self._set("closing", k, x))
        f.addWidget(self.closing)
        v.addWidget(g)
        v.addStretch(1)
        self.setWidget(box)
        self.load(None)

    # ------------------------------------------------------------------ what is shown
    def load(self, entry):
        self._loading, self.entry = True, entry
        m = self.win.m
        for w in (self.join_box, self.card_box, self.result_row):
            w.setVisible(entry is not None)
        self.closing.load(m.closing)
        if entry is None:
            self.who.setText(_tr("Choose a clip or a stage in the list, or on the timeline."))
            self._loading = False
            return
        self.who.setText("<b>" + entry.display().replace("<", "&lt;") + "</b>")
        self.join.load(entry.join)
        self.card_join.load(entry.card_join)
        c = entry.card
        self.card_box.setChecked(c.enabled)
        self.title.setText(c.title)
        self.sub.setText(c.subtitle)
        for w, x in ((self.title_size, c.title_size * 100), (self.sub_size, c.sub_size * 100), (self.title_y, c.title_y * 100),
                     (self.sub_y, c.sub_y * 100), (self.secs, c.seconds), (self.dim, c.image_dim * 100), (self.anim_ms, c.anim_ms)):
            w.setValue(float(x))
        for w, x in ((self.anim, c.text_anim), (self.motion, c.image_anim), (self.result, entry.result),
                     (self.back, c.image_from)):
            w.setCurrentIndex(max(0, w.findData(x)))
        self.picture.setText(os.path.basename(c.image))
        self.pick.setVisible(c.image_from == "")
        self.picture.setVisible(c.image_from == "")
        self.result_row.setVisible(entry.kind == KIND_STAGE)
        self._loading = False

    # ------------------------------------------------------------------ what is changed
    def _set(self, what, key, value):
        if self._loading or (self.entry is None and what != "closing"):
            return
        at = self.win.m.closing if what == "closing" else getattr(self.entry, what) if what else self.entry
        if getattr(at, key) == value:
            return
        self.win.begin_edit(N_("transition") if "join" in what or what == "closing" else N_("stage card"))
        setattr(at, key, value)
        self._done(key in ("image_from", "image"))

    def _done(self, reload=False):
        self.win.commit_edit()
        self.win.part_changed(self.entry)
        if reload:
            self.load(self.entry)

    def _everywhere(self, what):
        if self.entry is None:
            return
        self.win.begin_edit(N_("the same for all"))
        for e in self.win.m.entries:
            if e is self.entry or what != "join" and e.kind != KIND_STAGE:
                continue
            for name in ("card", "card_join") if what == "card" else (what,):
                setattr(e, name, copy.deepcopy(getattr(self.entry, name)))
        self._done()

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Picture behind the card"), self.win.m.base_dir or "",
                                           _tr("Pictures (*.png *.jpg *.jpeg *.webp);;All files (*)"))
        if f:
            self._set("card", "image", f)

    def play(self):
        """From a little before the cut."""
        tl = self.win.timeline.tl
        s = next((s for s in tl.slots if self.entry is not None and (s.entry is self.entry or s.owner is self.entry)), None) if tl else None
        if s is None:
            return
        self.win.stop_play()
        self.win.timeline.playhead = max(0.0, s.start - s.half - 0.4)
        self.win._scrubbed(self.win.timeline.playhead)
        self.win.toggle_play()
