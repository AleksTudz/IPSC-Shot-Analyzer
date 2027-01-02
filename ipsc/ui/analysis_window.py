"""Analysis: going through a run shot by shot, what if, and two shooters compared.

A window beside the main one, so the film can be watched while the shots are gone through: clicking
a shot shows it there. Everything marked here is an ordinary edit of the stage and can be undone.
The what-if runs change nothing but themselves.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..i18n import N_, lower_first, named, tr as _tr
from .. import aimed, compare, guns, overlay, review, scoring
from ..models import CAMERA_HUD, camera_of
from ..review import Bench, WhatIf
from .aim_tab import AimTab
from .aimed_view import AimedView
from .gun_picker import ICON, OwnGuns, choices
from .journal_tab import JournalTab

COLORS = {"S": "#8fb8d4", "A": "#e6e2d6", "C": "#d9b85c", "D": "#e08a4a", "M": "#ec5f52", "N": "#ec5f52", "X": "#7fa3d1", "": "#777d88"}
TIME_COLORS = {"first": "#8c939c", "split": "#7fb069", "transition": "#d6b25e", "move": "#6f8fb8", "reload": "#b58ad0", "gun": "#3cc4b6", "jam": "#ec5f52"}
GOOD, BAD, DIM, FIRST, SECOND = "#6cc78a", "#ec5f52", "#9aa1ad", "#d6b25e", "#7fa3d1"
KEYS = {Qt.Key_A: "A", Qt.Key_C: "C", Qt.Key_D: "D", Qt.Key_M: "M", Qt.Key_N: "N", Qt.Key_X: "X"}

PAUSE_KEYS = {Qt.Key_S: "S", Qt.Key_T: "T", Qt.Key_F: "F", Qt.Key_R: "R", Qt.Key_J: "J"}


def num(v, d=2, unit="", sign=False) -> str:
    if v is None:
        return "–"
    v = round(v, d)
    return f"{v if v else 0:{'+' if sign and v else ''}.{d}f}{unit}".replace("-", "−")


def dim(text="") -> QLabel:
    q = QLabel(text)
    q.setWordWrap(True)
    q.setStyleSheet(f"color:{DIM}")
    return q


class ShotStrip(QWidget):
    """Every shot as a box, position by position: what it was, and the time before it."""

    clicked = Signal(int)
    W, H, GAP, HEAD = 58, 54, 5, 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kinds, self.gaps, self.places, self.never, self.sure, self.changed = [], [], [], set(), [], set()
        self.sel = -1
        self.pauses, self.maybe, self.sorts, self.divided, self.change = {}, [], [], False, {}
        self.rects = []
        p = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        p.setHeightForWidth(True)
        self.setSizePolicy(p)
        self.setFocusPolicy(Qt.StrongFocus)

    def show_run(self, kinds, gaps, places, sure=None, never=(), changed=(), sel=-1, pauses=None, maybe=(), sorts=(),
                 divided=False, change=()):
        self.change = dict(change)
        self.divided = divided
        self.sorts = list(sorts)
        self.pauses, self.maybe = dict(pauses or {}), list(maybe)
        self.kinds, self.gaps, self.places = list(kinds), list(gaps), list(places)
        self.sure = list(sure) if sure is not None else [True] * len(self.kinds)
        self.never, self.changed, self.sel = set(never), set(changed), sel
        self.updateGeometry()
        self._place(self.width())
        self.setMinimumHeight(self.heightForWidth(max(200, self.width())))
        self.update()

    def _place(self, width):
        per = max(1, (width + self.GAP) // (self.W + self.GAP))
        self.rects, self.heads, y = [QRectF()] * len(self.kinds), [], 0
        for p in self.places:
            self.heads.append(y)
            y += self.HEAD
            for n, i in enumerate(range(p.first, min(p.last, len(self.rects)))):
                self.rects[i] = QRectF((n % per) * (self.W + self.GAP), y + (n // per) * (self.H + self.GAP), self.W, self.H)
            y += ((p.shots - 1) // per + 1) * (self.H + self.GAP) + 8
        return int(y)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(40, self._place(w))

    def sizeHint(self):
        return QSize(640, self.heightForWidth(640))

    def resizeEvent(self, e):
        self.setMinimumHeight(self.heightForWidth(self.width()))
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        self.setFocus()
        for i, r in enumerate(self.rects):
            if r.contains(e.position()):
                self.clicked.emit(i)
                return

    def keyPressEvent(self, e):
        # letters and arrows belong to the page: it knows what they mean here
        e.ignore()

    def paintEvent(self, _):
        self._place(self.width())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        small, big, head = QFont(self.font()), QFont(self.font()), QFont(self.font())
        small.setPointSizeF(max(7.5, self.font().pointSizeF() * 0.85))
        big.setPointSizeF(self.font().pointSizeF() * 1.45)
        big.setBold(True)
        head.setBold(True)
        for k, (q, y) in enumerate(zip(self.places, self.heads)):
            n = sum(i not in self.never for i in range(q.first, q.last))
            text = _tr("Position {0}:  {1} {1|shot|shots}", k + 1, n)
            if q.needed:
                more = n - q.needed
                text += _tr(", {0} needed", q.needed) + (_tr(", {0} extra", more) if more > 0 else _tr(", {0} short", -more) if more < 0 else "")
            p.setFont(head)
            p.setPen(QColor("#d8dbe2"))
            p.drawText(QRectF(0, y, self.width(), self.HEAD - 4), Qt.AlignLeft | Qt.AlignVCenter, text)
        for i, r in enumerate(self.rects):
            kind = self.kinds[i]
            col, off = QColor(COLORS[kind]), i in self.never
            if off or not self.sure[i]:
                col.setAlpha(90 if off else 130)
            p.setBrush(QColor("#343a45" if i == self.sel else "#23272f"))
            p.setPen(QPen(QColor("#ffffff") if i == self.sel else col, 2.2 if i == self.sel or i in self.changed else 1.2,
                          Qt.SolidLine if self.sure[i] else Qt.DashLine))
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)
            p.setPen(col)
            p.setFont(big)
            p.drawText(r.adjusted(0, 11 if i in self.change else 3, 0, -16 if i in self.change else -18), Qt.AlignCenter, {"X": "+", "": "?"}.get(kind, kind))
            p.setFont(small)
            p.setPen(QColor(DIM))
            p.drawText(r.adjusted(0, 30, 0, -4), Qt.AlignCenter, num(self.gaps[i]))
            said = self.pauses.get(i, "")
            if i and i < len(self.sorts):                           # the time before it, in the colour it has below
                tone = QColor(TIME_COLORS[self.sorts[i]])
                tone.setAlpha(255 if said in ("S", "T", "R", "J") or i in self.change or self.divided and self.sorts[i] == "move" else 90)
                p.fillRect(QRectF(r.left() + 9, r.bottom() - 6, r.width() - 18, 3), tone)
            if i in self.change and said != "J":                    # another weapon from here
                gw = guns.width(self.change[i][0], 9)
                guns.draw(p, self.change[i][0], r.center().x() - gw / 2, r.top() + 5, 9, QColor(TIME_COLORS["gun"]))
            elif said in ("R", "J") or i in self.maybe:               # a corner that says what the pause was
                tag = QRectF(r.right() - 19, r.top() + 3, 16, 16)
                tone = QColor(TIME_COLORS["jam" if said == "J" else "reload"])
                p.setPen(QPen(tone, 1.2))
                p.setBrush(tone if said else Qt.NoBrush)
                p.drawEllipse(tag)
                p.setFont(small)
                p.setPen(QColor("#12110e") if said else tone)
                p.drawText(tag, Qt.AlignCenter, {"R": "R", "J": "!"}.get(said, "?"))
            if off:
                p.setPen(QPen(QColor("#ffffff"), 1.6))
                p.drawLine(r.bottomLeft() + QPointF(8, -8), r.topRight() + QPointF(-8, 8))


class TimeBar(QWidget):
    """The run as one bar, divided into what the time went to."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = {}
        self.setMinimumHeight(50)

    def set(self, rows):
        self.rows = rows
        self.update()

    def paintEvent(self, _):
        total = sum(self.rows.values())
        if total <= 0:
            return
        p = QPainter(self)
        x, w = 0.0, self.width() / total
        for k, v in self.rows.items():
            if v <= 0:
                continue
            r = QRectF(x, 0, v * w, 24)
            p.fillRect(r.adjusted(0, 0, -1, 0), QColor(TIME_COLORS[k]))
            p.setPen(QColor("#12110e"))
            text = f"{num(v)} s"
            if p.fontMetrics().horizontalAdvance(text) < r.width() - 4:
                p.drawText(r, Qt.AlignCenter, text)
            p.setPen(QColor("#d8dbe2"))
            name = _tr(review.TIMES[k])
            if p.fontMetrics().horizontalAdvance(name) < r.width() - 2:
                p.drawText(QRectF(x, 26, r.width(), 22), Qt.AlignHCenter | Qt.AlignTop, name)
            x += v * w


class Curve(QWidget):
    """Who leads, through the stage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.c = None
        self.setMinimumHeight(170)

    def set(self, c):
        self.c = c
        self.update()

    def paintEvent(self, _):
        if self.c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = QRectF(46, 8, self.width() - 56, self.height() - 34)
        end = max(self.c.end, 0.1)
        ts = [i * end / 400 for i in range(401)]
        v = [self.c.lead(t) for t in ts]
        top, low = max(0.5, max(v)) * 1.1, min(-0.0, min(v)) * 1.1
        X = lambda t: a.left() + t / end * a.width()                            # noqa: E731
        Y = lambda q: a.bottom() - (q - low) / max(1e-6, top - low) * a.height()   # noqa: E731
        p.setPen(QPen(QColor("#59606c"), 1))
        p.drawLine(QPointF(a.left(), Y(0)), QPointF(a.right(), Y(0)))
        for part in self.c.parts:
            x = X(max(part.a[1], part.b[1]))
            p.setPen(QPen(QColor("#343a45"), 1, Qt.DashLine))
            p.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
        for name, col, clip in ((FIRST, FIRST, QRectF(0, 0, self.width(), Y(0))),
                                (SECOND, SECOND, QRectF(0, Y(0), self.width(), self.height()))):
            path = QPainterPath(QPointF(X(0), Y(0)))
            for t, q in zip(ts, v):
                path.lineTo(X(t), Y(q))
            fill = QPainterPath(path)
            fill.lineTo(X(end), Y(0))
            fill.closeSubpath()
            p.save()
            p.setClipRect(clip)
            c = QColor(col)
            c.setAlpha(60)
            p.fillPath(fill, c)
            p.setPen(QPen(QColor(col), 2.4))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.restore()
        p.setPen(QColor(DIM))
        p.drawText(QRectF(0, Y(0) - 9, 40, 18), Qt.AlignRight | Qt.AlignVCenter, _tr("even"))
        for q in ([max(v)] if max(v) > 0.3 else []) + ([min(v)] if min(v) < -0.3 else []):
            p.drawText(QRectF(0, Y(q) - 9, 40, 18), Qt.AlignRight | Qt.AlignVCenter, f"{abs(q):.1f} s")
        p.drawText(QRectF(a.left(), a.bottom() + 6, a.width(), 18), Qt.AlignRight, _tr("{0:.1f} s from the beep",
                                                                                       end))


def table(heads, wide=-1) -> QTableWidget:
    t = QTableWidget(0, len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.verticalHeader().hide()
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionMode(QTableWidget.NoSelection)
    t.setFocusPolicy(Qt.NoFocus)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    if wide < 0:
        t.horizontalHeader().setStretchLastSection(True)
    else:
        t.horizontalHeader().setSectionResizeMode(wide, QHeaderView.Stretch)
    t.horizontalHeader().setMinimumSectionSize(64)
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return t


def fill(t: QTableWidget, rows, colors=None):
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            it = QTableWidgetItem(str(v))
            it.setTextAlignment((Qt.AlignLeft if c == 0 else Qt.AlignRight) | Qt.AlignVCenter)
            if colors and colors.get((r, c)):
                it.setForeground(QColor(colors[(r, c)]))
            t.setItem(r, c, it)
    t.setFixedHeight(t.horizontalHeader().sizeHint().height() + sum(t.rowHeight(r) for r in range(len(rows))) + 6)


def scrolled(inner: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setWidget(inner)
    return s


class Kinds(QWidget):
    """The row of buttons that say what the chosen shot was."""

    picked = Signal(str)

    def __init__(self, parent=None, clear=True, metal=False):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.b = {}
        tips = {"M": _tr("A miss that was never made up for"), "N": _tr("Hit a no-shoot and nothing else"),
                "X": _tr("Brought no points: a make-up shot, or the miss it made up for")}
        for k, name in review.KINDS.items():
            b = QPushButton(f"{_tr(name)} ({k})")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setToolTip(tips.get(k, ""))
            b.clicked.connect(lambda _=False, k=k: self.picked.emit(k))
            self.b[k] = b
            h.addWidget(b)
            if k == "D" and metal:
                b = QPushButton(_tr("Steel") + " (E)")
                b.setCheckable(True)
                b.setAutoDefault(False)
                b.setToolTip(_tr("A hit on a popper or a plate. It counts as an alpha."))
                b.clicked.connect(lambda _=False: self.picked.emit("S"))
                self.b["S"] = b
                h.addWidget(b)
        if clear:
            b = QPushButton(_tr("Clear"))
            b.setAutoDefault(False)
            b.clicked.connect(lambda: self.picked.emit(""))
            h.addWidget(b)
        h.addStretch(1)

    def show_kind(self, kind):
        for k, b in self.b.items():
            b.setChecked(k == kind)


def aimed_row(pic, track, i):
    """Whether this picture shows that shot: the corrections are put in the picture's own places."""
    q = aimed.of(track).get(i)
    return pic.q if pic.q is not None and q is not None and pic.q.row["t"] == q.row["t"] else None


class AnalysisWindow(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle(_tr("Analysis"))
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(900, 820)
        self.setStyleSheet("QPushButton:checked { background:#d6b25e; color:#12110e; }")
        self.sel, self.idx, self.w = 0, 0, WhatIf()
        self._loading = False
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.who = QComboBox()
        self.who.currentIndexChanged.connect(self._who_changed)
        self.head = QLabel()
        self.head.setStyleSheet("font-weight:bold")
        top.addWidget(self.who)
        top.addWidget(self.head, 1)
        v.addLayout(top)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._review_tab(), _tr("Review"))
        self.tabs.addTab(self._what_tab(), _tr("What if"))
        self.tabs.addTab(self._compare_tab(), _tr("Compare"))
        self.redo, self.redoing = set(), None
        self.over_time = JournalTab(main)
        self.tabs.addTab(scrolled(self.over_time), _tr("Over time"))
        self.aim = AimTab(self)
        self.tabs.addTab(scrolled(self.aim), _tr("Transitions"))
        self.tabs.tabBar().moveTab(4, 1)                # beside Review
        self.tabs.currentChanged.connect(lambda i: self._tab(self.over_time) == i and self.over_time.reload())
        v.addWidget(self.tabs, 1)
        self.reload()

    def _tab(self, inner):
        """Where a tab is, by what is in it."""
        return next(i for i in range(self.tabs.count()) if self.tabs.widget(i) is inner or self.tabs.widget(i).isAncestorOf(inner))

    # ------------------------------------------------------------------ the stage
    @property
    def track(self):
        pr = self.main.project
        return pr.tracks[min(self.idx, len(pr.tracks) - 1)] if pr else None

    def _who_changed(self, i):
        if not self._loading and i >= 0:
            self.idx, self.sel, self.w = i, 0, WhatIf()
            self.reload()

    def reload(self):
        """The stage has changed, here or in the main window."""
        pr = self.main.project
        if pr is None:
            self.close()
            return
        self._loading = True
        n = self.main.n_tracks()
        self.idx = min(self.idx, n - 1)
        self.who.clear()
        self.who.addItems([t.shooter.name() for t in pr.tracks[:n]])
        self.who.setCurrentIndex(self.idx)
        self.who.setVisible(n > 1)
        self._loading = False
        t = self.track
        if (t.video_path, self.idx) != getattr(self, "_shown", None):      # another run: start from the real one
            self._shown, self.w, self.sel = (t.video_path, self.idx), WhatIf(), 0
        hf = scoring.is_hit_factor(pr.sport)
        self.head.setText("   ".join(x for x in (
            pr.stage_name or "", _tr("{0:g} points", t.shooter.score) if hf else "", f"{t.result_time():.2f} s" if t.result_time() else "",
            _tr("hit factor {0:.4f}", t.hit_factor()) if hf and t.hit_factor() else "") if x))
        self.tabs.setTabVisible(2, hf)
        self.tabs.setTabVisible(3, n > 1)
        shots = len(t.sorted_shots()) if t.beep_time is not None else 0
        self.sel = max(0, min(self.sel, shots - 1))
        self._load_review()
        self.aim.load()
        if hf:
            self._load_what()
        if n > 1:
            self._load_compare()

    def _change(self, label, fn):
        """An ordinary edit of the stage."""
        self.main.begin_edit(label)
        fn(self.track)
        self.main.refresh()             # comes back here through reload()

    def keyPressEvent(self, e):
        tab = self.tabs.currentIndex()
        k = KEYS.get(e.key())
        if tab in (0, 2) and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            if tab == 0 and e.key() == Qt.Key_E and scoring.is_hit_factor(self.main.project.sport):
                self._kind("S")
                return
            if k:
                self._kind(k) if tab == 0 else self._what_kind(k)
                return
            if tab == 0 and e.key() in PAUSE_KEYS:
                self._pause(PAUSE_KEYS[e.key()])
                return
            if e.key() in (Qt.Key_Left, Qt.Key_Right):
                self._pick(self.sel + (1 if e.key() == Qt.Key_Right else -1))
                return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            return
        super().keyPressEvent(e)

    def _pick(self, i, follow=True):
        t = self.track
        shots = t.sorted_shots()
        if not shots or not 0 <= i < len(shots):
            return
        self.sel = i
        if follow and hasattr(self.main, "show_shot"):
            self.main.show_shot(self.idx, shots[i])
        self._load_review()
        if scoring.is_hit_factor(self.main.project.sport):
            self._load_what()

    # ------------------------------------------------------------------ review
    def _review_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(dim(_tr("Click a shot to see it in the main window, and say what it was. The letters work as keys, and "
                        "the arrows move between shots. A dashed box hasn't been marked: it shows a guess.")))
        self.strip = ShotStrip()
        self.strip.clicked.connect(self._pick)
        v.addWidget(self.strip)
        self.shot_lbl = QLabel()
        v.addWidget(self.shot_lbl)
        self.kinds = Kinds(metal=True)
        self.kinds.picked.connect(self._kind)
        v.addWidget(self.kinds)
        row = QHBoxLayout()
        self.target_lbl = QLabel(_tr("Target:"))
        row.addWidget(self.target_lbl)
        self.b_target = {}
        for k, tip in (("paper", _tr("A paper target, with alpha, charlie and delta")),
                       ("popper", _tr("Steel that falls over. A hit counts as an alpha, and there is no charlie or delta")),
                       ("plate", _tr("Steel too, round or square. A hit counts as an alpha, and there is no charlie or delta"))):
            b = QPushButton(_tr(review.TARGETS[k]))
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=k: self._target(k))
            row.addWidget(b)
            self.b_target[k] = b
        row.addStretch(1)
        v.addLayout(row)
        self.aimed = AimedView()
        self.aimed.corrected.connect(lambda spot: self.aimed_at(self.sel, spot))
        self.aimed.measure.connect(self._measure_aim)
        self.aimed.forget.connect(self._forget_targets)
        row = QHBoxLayout()
        self.pause_lbl = QLabel(_tr("The time before this shot:"))
        row.addWidget(self.pause_lbl)
        self.b_pause = {}
        for k, name, tip in (("S", _tr("Split (S)"), _tr("Another shot on the same target")),
                             ("T", _tr("Transition (T)"), _tr("The first shot on a new target")),
                             ("F", _tr("Movement (F)"), _tr("The first shot from a new position. It can be a reload too.")),
                             ("R", _tr("Reload (R)"), _tr("A new magazine went in before this shot")),
                             ("J", _tr("Malfunction (J)"), _tr("Something went wrong with the gun before this shot")),
                             ("-", _tr("No reload"), _tr("Don't suggest a reload here"))):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=k: self._pause(k))
            if k != "-":
                row.addWidget(b)
            self.b_pause[k] = b
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        self.rounds_lbl = QLabel(_tr("Rounds in the gun"))
        self.rounds = QSpinBox()
        self.rounds.setRange(0, 200)
        self.rounds.setSpecialValueText("–")
        self.rounds.setKeyboardTracking(False)
        self.rounds.setToolTip(_tr("How many rounds the gun holds from the start. It helps the app to see where a reload must have "
                               "been."))
        self.rounds.valueChanged.connect(lambda n: self._loading or self._change(
            N_("rounds in the gun"), lambda t: setattr(t, "rounds_in_gun", n)))
        row.addWidget(self.rounds_lbl)
        row.addWidget(self.rounds)
        row.addSpacing(14)
        self.maybe_lbl = QLabel()
        self.maybe_lbl.setWordWrap(True)
        self.b_next = QPushButton(_tr("Show the next one"))
        self.b_next.setAutoDefault(False)
        self.b_next.clicked.connect(self._next_maybe)
        row.addWidget(self.maybe_lbl, 1)
        row.addWidget(self.b_pause["-"])
        row.addWidget(self.b_next)
        row.addStretch(0)
        v.addLayout(row)
        row = QHBoxLayout()
        self.gun_lbl = QLabel(_tr("Weapon from this shot:"))
        self.gun = QComboBox()
        self.gun.setIconSize(ICON)
        self.gun.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.gun.setToolTip(_tr("For stages with more than one weapon. It holds until the next change, so only say it on the "
                                "first shot and where they change."))
        self.gun.activated.connect(self._gun_chosen)
        row.addWidget(self.gun_lbl)
        row.addWidget(self.gun)
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        self.b_join, self.b_auto = (QPushButton(q) for q in (
            _tr("Join with the position before"), _tr("Find positions again")))
        for b, fn in ((self.b_join, lambda t: review.join_at(t, self._start_of(self.sel))), (self.b_auto, self._auto)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: self._change(N_("positions"), fn))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self.aimed)
        self.agree = QLabel()
        self.agree.setWordWrap(True)
        self.b_use = QPushButton(_tr("Use the marked hits as the result"))
        self.b_use.setAutoDefault(False)
        self.b_use.clicked.connect(lambda: self._change(N_("hits from the review"), review.use_as_result))
        row = QHBoxLayout()
        row.addWidget(self.agree, 1)
        row.addWidget(self.b_use)
        v.addLayout(row)
        self.place_table = table([_tr("Position"), _tr("Shots"), _tr("Needed"), _tr("Extra"), _tr("To first shot"), _tr("Average split"), _tr("Transitions"),
                                  _tr("Shooting"), _tr("To leaving"), _tr("Hits")])
        v.addWidget(self.place_table)
        self.gun_head = QLabel(_tr("<b>Weapon by weapon</b>"))
        v.addWidget(self.gun_head)
        self.gun_table = table([_tr("Weapon"), _tr("Shots"), _tr("Average split"), _tr("Transitions"), "A", "C", "D", "M"], 0)
        self.gun_table.setIconSize(ICON)
        v.addWidget(self.gun_table)
        row = QHBoxLayout()
        self.gun_note = QLabel()
        self.gun_note.setWordWrap(True)
        self.b_gun_use = QPushButton(_tr("Use these hits as the result"))
        self.b_gun_use.setAutoDefault(False)
        self.b_gun_use.clicked.connect(lambda: self._change(N_("hits for each weapon"), guns.use_hits))
        row.addWidget(self.gun_note, 1)
        row.addWidget(self.b_gun_use)
        v.addLayout(row)
        v.addWidget(QLabel(_tr("<b>Where the time went</b>")))
        self.bar = TimeBar()
        v.addWidget(self.bar)
        self.bar_note = dim()
        v.addWidget(self.bar_note)
        self.none = dim(_tr("There are no shots to go through yet. Set the beep and find or add the shots first."))
        v.addWidget(self.none)
        v.addStretch(1)
        return scrolled(w)

    # ------------------------------------------------------------------ what was aimed at
    def _measure_aim(self):
        self.tabs.setCurrentIndex(self._tab(self.aim))
        self.aim.start()

    def _forget_targets(self):
        aimed.taste().forget()
        self._load_review()

    def aimed_at(self, i, spot):
        """The user has pointed out the target for a shot, or said that there was none."""
        t = self.track
        if i not in aimed.of(t) or self.aim.worker:
            return
        img = next((p.img for p in (self.aimed.pic, self.aim.shot) if p.img is not None and p.q is aimed_row(p, t, i)), None)
        redo = []
        kind = review.targets_said(t)[i]
        self._change(N_("target put right"), lambda t: redo.extend(aimed.correct(t, i, spot, img, kind)))
        self.redo |= {t.aimed[n]["t"] for n in redo}
        self._time_again()

    def _target(self, kind):
        """What kind of target the chosen shot was at. Again takes it back."""
        t, i = self.track, self.sel
        said = review.targets_said(t)[i]
        q = aimed.of(t).get(i)
        self._change(N_("kind of target"), lambda t: review.set_target(t, i, "" if said == kind else kind))
        if said != kind and q is not None and q.size and q.kind != kind and not self.aim.worker:
            c = q.row["c"][q.row["pick"]]               # the same place, with another outline
            self.aimed_at(i, (c[0], c[1]))

    def _time_again(self):
        """The moments that a correction has made unknown, found anew behind the scenes. One at a time."""
        t = self.track
        if self.redoing or not self.redo or t is None or len(t.gun_spot) != 3:
            return
        from .main_window import Worker
        which, self.redo = [n for n, r in enumerate(t.aimed) if r["t"] in self.redo], set()
        args = (t.video_path, t.sorted_shots(), t.beep_time, list(t.gun_spot), copy.deepcopy(t.aimed), list(t.aim_off), which)
        w = Worker(lambda prog, stop: aimed.again(*args, prog, stop))
        self.redoing = (w, t.video_path, which)
        w.done.connect(self._timed)
        w.failed.connect(lambda _: self._timed(None))
        self.main.workers.append(w)
        w.start()

    def _timed(self, rows):
        (w, path, which), self.redoing = self.redoing, None
        if w in self.main.workers:
            self.main.workers.remove(w)
        w.wait(3000)
        for t in self.main.project.tracks if rows and self.main.project else ():
            if t.video_path != path:
                continue
            for n in which:
                # taken back or corrected again meanwhile: then it is no longer about this target
                r = next((r for r in t.aimed if r["t"] == rows[n]["t"] and r["pick"] == rows[n]["pick"]), None)
                if r is not None:
                    r.update({q: rows[n].get(q) for q in ("since", "from", "lost")})
        if self.redo:
            self._time_again()
        else:
            self.main.refresh()

    def _start_of(self, i):
        return next((p.first for p in review.places(self.track) if p.first <= i < p.last), 0)

    @staticmethod
    def _auto(t):
        t.place_by_hand, t.place_starts, t.place_needs = False, [], []

    def _kind(self, k):
        i, n = self.sel, len(self.track.sorted_shots())
        if not n:
            return
        if k and i + 1 < n:
            self.sel = i + 1                 # on to the next one, so a run can be typed straight through
        self._change(N_("what a shot was"), lambda t: self._mark(t, i, k))
        if self.sel != i and hasattr(self.main, "show_shot"):
            self.main.show_shot(self.idx, self.track.sorted_shots()[self.sel])

    @staticmethod
    def _mark(t, i, k):
        if k == "S":
            return review.hit_steel(t, i)
        if k in tuple("ACD") and review.targets_said(t)[i] == "steel":
            review.set_target(t, i, "")                 # it was said with the same row of buttons, so it is taken back there
        review.mark(t, i, k)

    def _pause(self, k):
        i = self.sel
        if i:
            self._change(N_("the time before a shot"), lambda t: review.say_before(t, i, k))

    def _gun_chosen(self, k):
        gun, i = self.gun.itemData(k), self.sel
        if gun == "own":
            d = OwnGuns(self)
            d.exec()
            gun = d.added
            d.deleteLater()
            if gun is None:
                self._load_review()
                return
        self._change(N_("weapon"), lambda t: guns.use_from(t, i, tuple(gun) if gun else None))

    def _load_guns(self, t, i, hf):
        begin, row, pr = guns.starts(t), guns.of_shots(t), self.main.project
        self.gun.clear()
        was = row[i - 1] if i else None
        self.gun.addItem(_tr("Not said") if was is None else _tr("The same as before ({0})", guns.title(was)), None)
        for g in choices(pr.tracks):
            self.gun.addItem(guns.icon(g[0]), guns.title(g), list(g))
        self.gun.insertSeparator(self.gun.count())
        self.gun.addItem(_tr("Own weapons…"), "own")
        self.gun.setCurrentIndex(max(0, next((k for k in range(self.gun.count()) if i in begin
                                              and self.gun.itemData(k) == list(begin[i])), 0)))
        has = bool(t.guns and guns.used(t))
        self.gun_head.setVisible(has)
        self.gun_table.setVisible(has)
        off = has and hf and guns.off(t)
        done = review.gun_changes(t) if has else []
        self.gun_note.setVisible(bool(off or done))
        self.b_gun_use.setVisible(off)
        self.gun_note.setText(" ".join(q for q in (
            _tr("Weapon changes: ") + ", ".join(_tr("{0} s on the move", num(r["time"])) if r["moving"] else f"{num(r['time'])} s"
                                                 for r in done) + "." if done else "",
            _tr("<span style='color:{0}'>The hits for the weapons together are not the stage's hits.</span>", COLORS["C"])
            if off else "") if q))
        if not has:
            return
        rows = guns.facts(t)
        for c in range(4, 8):
            self.gun_table.setColumnHidden(c, not hf)
        fill(self.gun_table, [[guns.title(q["gun"]), q["shots"], num(q["split"]), num(q["transition"]), "", "", "", ""] for q in rows])
        for k, q in enumerate(rows):
            self.gun_table.item(k, 0).setIcon(guns.icon(q["gun"][0]))
            for c, kind in enumerate(guns.HITS, 4):
                s = self.gun_table.cellWidget(k, c)
                if s is None:
                    s = QSpinBox()
                    s.setRange(0, 999)
                    s.setKeyboardTracking(False)
                    s.valueChanged.connect(lambda n, k=k, kind=kind: self._gun_hits(k, kind, n))
                    self.gun_table.setCellWidget(k, c, s)
                s.blockSignals(True)
                s.setValue((q["hits"] or {}).get(kind, 0))
                s.blockSignals(False)

    def _gun_hits(self, k, kind, n):
        def put(t):
            all_ = guns.used(t)
            if k < len(all_):
                guns.set_hits(t, all_[k], kind, n)
        QTimer.singleShot(0, lambda: self._change(N_("hits for each weapon"), put))

    def _next_maybe(self):
        may = review.maybe_reloads(self.track)
        if may:
            i = next((q for q in may if q > self.sel), may[0])
            self.sel = i
            shots = self.track.sorted_shots()
            if hasattr(self.main, "show_shot"):             # a little before the middle of the pause
                self.main.show_shot(self.idx, shots[i - 1] + 0.4 * (shots[i] - shots[i - 1]))
            self._load_review()

    def _needed(self, k, n):
        # after the box is done with its own click: the table it sits in is filled anew
        QTimer.singleShot(0, lambda: self._change(N_("shots needed"), lambda t: review.need(t, k, n)))

    def _load_review(self):
        t = self.track
        now = review.places(t)
        has = bool(now)
        self.aimed.setVisible(False)
        for q in (self.strip, self.shot_lbl, self.kinds, self.b_join, self.b_auto, self.agree, self.b_use,
                  self.place_table, self.bar, self.bar_note, self.pause_lbl, *self.b_pause.values(), self.rounds_lbl,
                  self.rounds, self.target_lbl, *self.b_target.values(), self.maybe_lbl, self.b_next, self.gun_lbl, self.gun, self.gun_head, self.gun_table, self.gun_note,
                  self.b_gun_use):
            q.setVisible(has)
        self.none.setVisible(not has)
        if not has:
            return
        said, guess = review.marks(t), review.filled(t)
        g, rel = review.gaps(t), t.rel_shots()
        hf = scoring.is_hit_factor(self.main.project.sport)
        self.strip.show_run(review.seen_as(t, guess if hf else said), g, now, [bool(k) for k in said], sel=self.sel,
                            pauses=review.pauses(t), maybe=review.maybe_reloads(t), sorts=review.sorts(t, now),
                            divided=t.place_by_hand, change=guns.changes(t))
        i = self.sel
        aimed.learn(t)                      # also when a correction has been undone
        hud = camera_of(self.main.project, t) == CAMERA_HUD
        self.aimed.load(t, i, aimed.of(t) if hud else {}, self.aim.can() if hasattr(self, "aim") else False)
        self._load_guns(t, i, hf)
        what, may = review.pauses(t).get(i, ""), review.maybe_reloads(t)
        for k, b in self.b_pause.items():
            b.setChecked(what == k or k == "F" and 0 < i == self._start_of(i))
            b.setEnabled(i > 0 and not (k in "STR" and i in self.strip.change))      # it was a change of weapon
        self.rounds.blockSignals(True)
        self.rounds.setValue(t.rounds_in_gun)
        self.rounds.blockSignals(False)
        done = review.reloads(t, now)
        text = []
        if done:
            text.append(_tr("Reloads: ") + ", ".join(_tr("{0} s on the move", num(r["time"])) if r["moving"] else f"{num(r['time'])} s" for r in done) + ".")
        if may:
            n = len(may)
            text.append(_tr("<span style='color:{0}'>{1} {1|pause|pauses} could be a reload, marked with a question "
                            "mark.</span>", TIME_COLORS['reload'], n))
        self.maybe_lbl.setText(" ".join(text))
        self.maybe_lbl.setVisible(bool(text))
        self.b_next.setVisible(bool(may))
        self.b_pause["-"].setVisible(i in may or what == "-")
        self.shot_lbl.setText(_tr("<b>Shot {0}</b> at {1} s, {2} s after {3}", i + 1, num(rel[i], 3), num(g[i], 3),
                                  _tr('the beep') if i == 0 else _tr('the one before'))
                              + ("" if what in ("S", "T") else {
                                  "move": "" if t.place_by_hand else
                                  _tr(". Counted as a movement: the app found a new position here."),
                                  "split": _tr(". Counted as a split, going by the time."),
                                  "transition": _tr(". Counted as a transition, going by the time.")}.get(review.sorts(t, now)[i], "")))
        self.kinds.setVisible(hf)
        self.kinds.show_kind(review.seen_as(t, said)[i])
        at_ = review.targets(t)[i]
        for k in "CD":
            self.kinds.b[k].setEnabled(at_ not in ("popper", "plate"))
        self.target_lbl.setVisible(hf)
        for k, b in self.b_target.items():
            b.setVisible(hf)
            b.setChecked(k == at_)
        start = self._start_of(i)
        self.b_join.setEnabled(start > 0)
        self.b_auto.setEnabled(t.place_by_hand)
        left, off = said.count(""), review.differences(t)
        self.agree.setVisible(hf)
        self.b_use.setVisible(hf and not left and bool(off))
        if left:
            self.agree.setText(_tr("{0} of {1} shots marked.", len(said) - left, len(said)))
        elif off:
            names = ", ".join(_tr("{0} too many: {1}", _tr(review.KINDS[k]), v) if v > 0 else
                              _tr("{0} too few: {1}", _tr(review.KINDS[k]), -v) for k, v in off.items())
            self.agree.setText(_tr("<span style='color:{0}'>All shots marked, but they don't match the "
                                   "entered result: {1}.</span>", COLORS['C'],
                                   names))
        else:
            self.agree.setText(_tr("<span style='color:{0}'>All shots marked, and they match the "
                                   "result.</span>", GOOD))

        at = review.limit(review.inner(t, now))
        rows, cols = [], {}
        for k, p in enumerate(now):
            f = review.place_facts(t, p, at)
            f["kinds"] = {"A": f["kinds"].get("A", 0) - f["steel"], "S": f["steel"], **{q: n for q, n in f["kinds"].items() if q != "A"}}
            hits = "  ".join(f"{n} {_tr('extra') if q == 'X' else _tr('Steel').lower() if q == 'S' else q}" for q, n in f["kinds"].items() if n)
            rows.append([k + 1, f["shots"], "", num(f["extra"], 0), num(f["first"]), num(f["split"]), num(f["transition"]),
                         num(f["shooting"]), num(f["leave"]), hits])
            if f["extra"]:
                cols[(k, 3)] = COLORS["C"] if f["extra"] > 0 else BAD
        self.place_table.setColumnHidden(4, all(r[4] == "–" for r in rows))
        self.place_table.setColumnHidden(8, all(r[8] == "–" for r in rows))
        fill(self.place_table, rows, cols)
        for k, p in enumerate(now):
            s = self.place_table.cellWidget(k, 2)
            if s is None:
                s = QSpinBox()
                s.setRange(0, 99)
                s.setSpecialValueText("–")
                s.setKeyboardTracking(False)
                s.setToolTip(_tr("How many shots this position takes. Shots over that are extra."))
                s.valueChanged.connect(lambda n, k=k: self._needed(k, n))
                self.place_table.setCellWidget(k, 2, s)
            s.blockSignals(True)
            s.setValue(p.needed)
            s.blockSignals(False)
        self.bar.set(review.totals(t, now, at))
        self.bar_note.setText(_tr("Up to {0} s between two shots in the same position counts as a split, "
                                  "more than that as a transition. ", num(at)) + _tr("What you mark yourself always goes first. ") + (_tr("The positions come from the film.") if any(p.arrive is not None for p in now)
                                                  else _tr("You divided the positions.") if t.place_by_hand else
                                                  _tr("The positions are found from the long pauses. Correct them above if needed.")))

    # ------------------------------------------------------------------ what if
    def _what_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGridLayout()
        self.hf_real, self.hf_new = QLabel(), QLabel()
        self.hf_real.setStyleSheet("font-size:26px; font-weight:bold; color:#9aa1ad")
        self.hf_new.setStyleSheet("font-size:44px; font-weight:bold; color:#d6b25e")
        g.addWidget(dim(_tr("Real run")), 0, 0)
        g.addWidget(dim(_tr("What if")), 0, 1)
        g.addWidget(self.hf_real, 1, 0, Qt.AlignBottom)
        g.addWidget(self.hf_new, 1, 1, Qt.AlignBottom)
        self.what_say = QLabel()
        self.what_say.setWordWrap(True)
        g.addWidget(self.what_say, 0, 2, 2, 1)
        g.setColumnStretch(2, 1)
        g.setHorizontalSpacing(26)
        v.addLayout(g)
        self.what_strip = ShotStrip()
        self.what_strip.clicked.connect(self._pick)
        v.addWidget(self.what_strip)
        row = QHBoxLayout()
        self.what_kinds = Kinds(clear=False)
        self.what_kinds.picked.connect(self._what_kind)
        self.b_never = QPushButton(_tr("Never fired it"))
        self.b_never.setCheckable(True)
        self.b_never.setAutoDefault(False)
        self.b_never.clicked.connect(self._what_never)
        row.addWidget(self.what_kinds)
        row.addWidget(self.b_never)
        v.addLayout(row)
        self.what_guess = dim()
        v.addWidget(self.what_guess)

        two = QHBoxLayout()
        left = QWidget()
        f = QFormLayout(left)
        f.setContentsMargins(0, 0, 12, 0)
        f.addRow(QLabel(_tr("<b>Change the whole run</b>")))
        self.sl = {}
        for key, name, hi, k, unit in (("split_pct", _tr("Splits faster by"), 30, 1.0, " %"),
                                       ("transition_pct", _tr("Transitions faster by"), 30, 1.0, " %"),
                                       ("move_s", _tr("Each change of position faster by"), 20, 0.1, " s"),
                                       ("first_s", _tr("First shot faster by"), 20, 0.05, " s"),
                                       ("reload_s", _tr("Each reload standing faster by"), 20, 0.1, " s"),
                                       ("gun_s", _tr("Each weapon change standing faster by"), 20, 0.1, " s"),
                                       ("aim_s", _tr("Sooner once the aim is on a new target by"), 10, 0.05, " s")):
            s, lab = QSlider(Qt.Horizontal), QLabel()
            s.setRange(0, hi)
            lab.setMinimumWidth(52)
            h = QHBoxLayout()
            h.addWidget(s, 1)
            h.addWidget(lab)
            f.addRow(name, h)
            if key == "gun_s":
                self.gun_row = (f, h)
            if key == "aim_s":
                self.aim_row = (f, h)
            s.valueChanged.connect(lambda n, key=key, k=k: self._what_set(key, n * k))
            self.sl[key] = (s, lab, k, unit)
        self.sp = {}
        for key, name in (("no_shoot", _tr("No-shoots, more or fewer")), ("procedurals", _tr("Procedurals, more or fewer"))):
            s = QSpinBox()
            s.setRange(-20, 20)
            s.valueChanged.connect(lambda n, key=key: self._what_set(key, n))
            f.addRow(name, s)
            self.sp[key] = s
        two.addWidget(left, 1)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(QLabel(_tr("<b>What gives the most</b>")))
        rv.addWidget(dim(_tr("Each change on its own. Click to try it.")))
        self.ideas = []
        for n in range(7):
            q = QPushButton()
            q.setAutoDefault(False)
            q.setStyleSheet("text-align:left; padding:5px 10px")
            q.clicked.connect(lambda _=False, n=n: self._what_try(self.idea_rows[n][1]))
            rv.addWidget(q)
            self.ideas.append(q)
        self.worth = dim()
        rv.addWidget(self.worth)
        rv.addStretch(1)
        two.addWidget(right, 1)
        v.addLayout(two)

        row = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.activated.connect(self._what_open)
        for name, fn in ((_tr("Back to the real run"), self._what_reset), (_tr("Save…"), self._what_save), (_tr("Delete"), self._what_delete)):
            b = QPushButton(name)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            row.addWidget(b)
            if fn == self._what_delete:
                self.b_delete = b
        row.addStretch(1)
        row.addWidget(QLabel(_tr("Saved")))
        row.addWidget(self.saved)
        v.addLayout(row)
        v.addWidget(dim(_tr("Everything here is an estimate. Without a shot, the next one comes that much sooner; the rest of the run "
                        "is taken to go the same. Your real result is never changed.")))
        v.addStretch(1)
        return scrolled(w)

    def _what_set(self, key, value):
        if not self._loading:
            setattr(self.w, key, value)
            self._load_what()

    def _what_kinds_now(self):
        b = Bench(self.track)
        return list(self.w.kinds) if len(self.w.kinds) == len(b.kinds) else list(b.kinds)

    def _what_kind(self, k):
        row = self._what_kinds_now()
        if self.sel < len(row) and any(row):
            row[self.sel] = k
            self.w.kinds = row
            self.w.never = [i for i in self.w.never if i != self.sel]
            self._load_what()

    def _what_never(self):
        i = self.sel
        self.w.never = [q for q in self.w.never if q != i] if i in self.w.never else sorted(self.w.never + [i])
        self._load_what()

    def _what_reset(self):
        self.w = WhatIf()
        self._load_what()

    def _what_try(self, w):
        self.w = WhatIf.from_dict(w.to_dict())
        self._load_what()

    def _what_save(self):
        name, ok = QInputDialog.getText(self, _tr("Save what-if run"), _tr("Name:"), text=self.w.name or _tr("What if"))
        name = name.strip()
        if ok and name:
            self.w.name = name
            row = self.w.to_dict()
            self._change(N_("save a what-if run"), lambda t: setattr(
                t, "what_ifs", [q for q in t.what_ifs if q.get("name") != name] + [row]))

    def _what_delete(self):
        name = self.saved.currentText()
        self._change(N_("delete a what-if run"), lambda t: setattr(t, "what_ifs", [q for q in t.what_ifs if q.get("name") != name]))

    def _what_open(self, i):
        row = self.saved.itemData(i)
        self.w = WhatIf.from_dict(row) if row else WhatIf()
        self._load_what()

    def _load_what(self):
        self._loading = True
        t = self.track
        b = Bench(t)
        self.bench = b
        w = self.w
        p0, t0, h0 = b.real()
        p1, t1, h1 = b.run(w)
        kinds = w.kinds if len(w.kinds) == len(b.kinds) else b.kinds
        w.never = [i for i in w.never if i < len(b.kinds)]
        self.hf_real.setText(num(h0))
        self.hf_new.setText(num(h1))
        if h0 <= 0 and h1 <= 0:
            say = _tr("Enter the hits and find the shots first: the hit factor is needed to compare with.")
        elif abs(h1 - h0) < 5e-5 and abs(t1 - t0) < 5e-4:
            say = _tr("{0:g} points in {1} s. Change a shot below, or the whole run.", p0, num(t0))
        else:
            col = GOOD if h1 >= h0 else BAD
            pct = f" ({num((h1 / h0 - 1) * 100, 1, ' %', True)})" if h0 > 0 else ""
            say = (_tr("<b style='color:{0}'>{1} hit factor{2}</b><br>{3:g} points in {4} s, against {5:g} "
                       "in {6} s.", col, num(h1 - h0, 2, '', True), pct, p1, num(t1), p0,
                       num(t0)))
            (c0, r0, of), (c1, r1, _) = b.standing(h0), b.standing(h1)
            if c1 is not None:
                say += _tr("<br>Stage result {0} % instead of {1} %", num(c1, 1), num(c0, 1))
                say += _tr(", place {0} instead of {1} of {2} in the division.", r1, r0, of) if of else "."
        self.what_say.setText(say)
        self.gun_row[0].setRowVisible(self.gun_row[1], "gun" in b.sorts)
        self.aim_row[0].setRowVisible(self.aim_row[1], bool(b.held))
        now = {i for i, (a, c) in enumerate(zip(kinds, b.kinds)) if a != c}
        self.what_strip.show_run(kinds, b.gaps, b.places, [bool(k) for k in kinds], w.never, now, self.sel)
        if self.sel < len(kinds):
            self.what_kinds.show_kind(kinds[self.sel])
        self.b_never.setChecked(self.sel in w.never)
        self.what_kinds.setEnabled(any(kinds))
        self.b_never.setEnabled(bool(kinds))
        self.what_guess.setVisible(b.guessed)
        self.what_guess.setText(_tr("You haven't marked all shots under Review, so which shot was what is partly a guess here. "
                                "That matters most for the extra shots."))
        for key, (s, lab, k, unit) in self.sl.items():
            v = getattr(w, key)
            s.setValue(round(v / k))
            lab.setText(num(v, 0 if k >= 1 else 2, unit))
        for key, s in self.sp.items():
            s.setValue(getattr(w, key))
        self.idea_rows = b.ideas()[:len(self.ideas)]
        for n, q in enumerate(self.ideas):
            q.setVisible(n < len(self.idea_rows))
            if n < len(self.idea_rows):
                q.setText(f"{num(self.idea_rows[n][2], 2, '', True)}    {self.idea_rows[n][0]}")
        c = b.worth()
        self.worth.setText(_tr("At this hit factor an alpha instead of a charlie is worth {0} s, and instead "
                               "of a delta {1} s. A miss costs {2} s and a no-shoot {3} s.",
                               num(c['C']), num(c['D']), num(c['M'], 1), num(c['N'], 1)) if c else "")
        self.saved.clear()
        self.saved.addItem(_tr("Real run"), None)
        for row in t.what_ifs:
            self.saved.addItem(row.get("name", _tr("What if")), row)
        self.saved.setCurrentIndex(max(0, self.saved.findText(w.name)) if w.name else 0)
        self.b_delete.setEnabled(self.saved.currentIndex() > 0)
        self._loading = False

    # ------------------------------------------------------------------ compare
    def _compare_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.verdict = QLabel()
        self.verdict.setWordWrap(True)
        self.verdict.setStyleSheet("font-size:17px; font-weight:bold")
        v.addWidget(self.verdict)
        self.cmp_note = dim()
        v.addWidget(self.cmp_note)
        self.parts = table(["", "", "", _tr("Gain")], 0)
        v.addWidget(self.parts)
        self.curve_lbl = QLabel(_tr("<b>Lead through the stage</b>"))
        v.addWidget(self.curve_lbl)
        self.curve = Curve()
        v.addWidget(self.curve)
        self.fig_lbl = QLabel(_tr("<b>Side by side</b>"))
        v.addWidget(self.fig_lbl)
        self.figures = table(["", "", "", _tr("Difference")], 0)
        v.addWidget(self.figures)
        self.why_lbl = QLabel(_tr("<b>Why the hit factors differ</b>"))
        v.addWidget(self.why_lbl)
        self.why = table(["", _tr("Hit factor")], 0)
        v.addWidget(self.why)
        self.best = QLabel()
        self.best.setWordWrap(True)
        v.addWidget(self.best)
        self.b_copy = QPushButton(_tr("Copy as a table"))
        self.b_copy.setAutoDefault(False)
        self.b_copy.clicked.connect(self._copy)
        v.addWidget(self.b_copy, 0, Qt.AlignLeft)
        v.addStretch(1)
        return scrolled(w)

    def comparison(self):
        return overlay.Composer(self.main.project, self.main.infos).comparison()

    def _load_compare(self):
        c = self.c = self.comparison()
        for q in (self.parts, self.curve_lbl, self.curve, self.fig_lbl, self.figures, self.why_lbl, self.why, self.best,
                  self.b_copy):
            q.setVisible(c is not None)
        if c is None:
            self.verdict.setText(_tr("There isn't enough to compare yet."))
            self.cmp_note.setText(_tr("Both shooters need a beep, and either shots or a trace from above. Follow both shooters, or "
                                  "find the shots in both videos."))
            return
        names = [t.shooter.name() for t in c.tracks]
        self.verdict.setText(compare.sentence(c))
        note = (_tr("Divided where both of them stood. A stop only one of them made is counted in the part where it happened.")
                if c.by == "film" else _tr("There is no trace to go by for both, so the run is divided by the shots."))
        if c.by == "film" and not all(s.shots for s in c.sides):
            note += _tr(" Shots aren't known for both, so it is compared up to the last place both arrived at.")
        if self.main.aligning():
            note = _tr("The two bays are being lined up. This will be updated when that is done. ") + note
        self.cmp_note.setText(note)
        rows, cols = [], {}
        for k, p in enumerate(c.parts):
            name = named(p.name, _tr)
            if any(p.only) and c.by == "film":
                name += "  (" + ", ".join(_tr("{0} {0|stop|stops} more: {1}", n, names[i]) for i, n in enumerate(p.only) if n) + ")"
            cols[(len(rows), 3)] = GOOD if p.gain > 0.005 else BAD if p.gain < -0.005 else DIM
            rows.append([name, f"{num(p.time(0))} s", f"{num(p.time(1))} s", num(p.gain, 2, " s", True)])
            if p.kind != "place" or not any(c.shots_in(k, i) for i in (0, 1)):
                continue
            for key in ("shots", "extra", "first", "split", "transition", "reload", "leave"):
                a, b = (c.part_value(key, k, i) for i in (0, 1))
                if a is None and b is None:
                    continue
                d, unit = (0, "") if key in ("shots", "extra") else (2, " s")
                for q in range(4):
                    cols[(len(rows), q)] = DIM
                rows.append([f"      {lower_first(_tr(compare.FIELDS[key]))}", num(a, d, unit if a is not None else ""),
                             num(b, d, unit if b is not None else ""), ""])
        cols[(len(rows), 3)] = GOOD if c.total > 0.005 else BAD if c.total < -0.005 else DIM
        rows.append([_tr("Together"), f"{num(c.parts[-1].a[1])} s", f"{num(c.parts[-1].b[1])} s", num(c.total, 2, " s", True)])
        self.parts.setHorizontalHeaderLabels(["", names[0], names[1], _tr("{0} gains", names[0])])
        fill(self.parts, rows, cols)
        self.curve.set(c)

        rows, cols = [], {}
        for key, name in compare.WHOLE.items():
            if key == "cmp_hf":
                continue
            (a, ta), (b, tb) = (compare.whole_value(c, key, i, 1e6) for i in (0, 1))
            if a is None and b is None:
                continue
            g = compare.gain(key, a, b)
            d = "–" if a is None or b is None else num(a - b, 0 if key in ("cmp_extra", "cmp_places", "cmp_reloads") else 2, "", True)
            if g and abs(g) > 0.004:
                cols[(len(rows), 1 if g > 0 else 2)] = GOOD
            rows.append([_tr(name), ta, tb, d])
        on = [list(aimed.first_ones(t).values()) for t in c.tracks]
        if any(on):
            a, b = (sum(v) / len(v) if v else None for v in on)
            if a is not None and b is not None and abs(a - b) > 0.004:
                cols[(len(rows), 1 if a < b else 2)] = GOOD
            rows.append([_tr("Aim on a new target before the shot"), num(a, 2, " s"), num(b, 2, " s"),
                         "–" if a is None or b is None else num(a - b, 2, "", True)])
        if scoring.is_hit_factor(self.main.project.sport):
            for name, fn, d in ((_tr("Hits  A / C / D / M"), lambda s: f"{s.alpha} / {s.charlie} / {s.delta} / {s.mike}", None),
                                (_tr("No-shoots and procedurals"), lambda s: s.no_shoot + s.procedurals, 0),
                                (_tr("Points"), lambda s: s.score, 0)):
                a, b = (fn(t.shooter) for t in c.tracks)
                if any(t.shooter.scored_rounds or t.shooter.score for t in c.tracks):
                    rows.append([name, a if d is None else f"{a:g}", b if d is None else f"{b:g}",
                                 "" if d is None else num(a - b, 0, "", True)])
        self.figures.setHorizontalHeaderLabels(["", names[0], names[1], _tr("Difference")])
        fill(self.figures, rows, cols)

        y = c.why() if scoring.is_hit_factor(self.main.project.sport) else None
        self.why_lbl.setVisible(True)
        self.why.setVisible(y is not None)
        if y is None:
            self.why_lbl.setText(_tr("Enter both shooters' hits to see how much is time and how much is points."))
        else:
            self.why_lbl.setText(_tr("<b>Why the hit factors differ</b>: {0} {1}, {2} {3}", names[0],
                                     num(y['hf'][0]), names[1], num(y['hf'][1])))
            rows = [[_tr("Time"), num(y["time"], 2, "", True)]]
            label = {**review.TIMES, "timer": _tr("The shot timer against the film")}
            rows += [[f"      {lower_first(_tr(label[k]))}", num(v, 2, "", True)] for k, v in y["rows"].items()]
            rows += [[_tr("Points"), num(y["points"], 2, "", True)], [_tr("Together, in favour of {0}", names[0]), num(y["gain"], 2, "", True)]]
            col = {(r, 1): GOOD if not q[1].startswith("−") else BAD for r, q in enumerate(rows)}
            fill(self.why, rows, col)
        fastest = min(c.parts[-1].a[1], c.parts[-1].b[1])
        self.best.setText(_tr("<b>Best of both:</b> the faster of the two in every part gives {0} s, {1} s "
                              "faster than the quicker of them.", num(c.best()),
                              num(fastest - c.best())))

    def _copy(self):
        out = [self.verdict.text(), ""]
        for t in (self.parts, self.figures, self.why):
            if t.isVisible() or t.rowCount():
                out.append("\t".join(t.horizontalHeaderItem(c).text() for c in range(t.columnCount())))
                out += ["\t".join(t.item(r, c).text().strip() for c in range(t.columnCount())) for r in range(t.rowCount())]
                out.append("")
        QApplication.clipboard().setText("\n".join(out))
        self.b_copy.setText(_tr("Copied"))
