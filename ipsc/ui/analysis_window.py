"""Analysis: going through a run shot by shot, what if, and two shooters compared.

A window beside the main one, so the film can be watched while the shots are gone through: clicking
a shot shows it there. Everything marked here is an ordinary edit of the stage and can be undone.
The what-if runs change nothing but themselves.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import compare, overlay, review, scoring
from ..review import Bench, WhatIf
from .journal_tab import JournalTab

COLORS = {"A": "#e6e2d6", "C": "#d9b85c", "D": "#e08a4a", "M": "#ec5f52", "N": "#ec5f52", "X": "#7fa3d1", "": "#777d88"}
TIME_COLORS = {"first": "#8c939c", "split": "#7fb069", "transition": "#d6b25e", "move": "#6f8fb8", "reload": "#b58ad0", "jam": "#ec5f52"}
GOOD, BAD, DIM, FIRST, SECOND = "#6cc78a", "#ec5f52", "#9aa1ad", "#d6b25e", "#7fa3d1"
KEYS = {Qt.Key_A: "A", Qt.Key_C: "C", Qt.Key_D: "D", Qt.Key_M: "M", Qt.Key_N: "N", Qt.Key_X: "X"}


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
        self.pauses, self.maybe = {}, []
        self.rects = []
        p = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        p.setHeightForWidth(True)
        self.setSizePolicy(p)
        self.setFocusPolicy(Qt.StrongFocus)

    def show_run(self, kinds, gaps, places, sure=None, never=(), changed=(), sel=-1, pauses=None, maybe=()):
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
            text = f"Position {k + 1}:  {n} shot{'s' if n != 1 else ''}"
            if q.needed:
                more = n - q.needed
                text += f", {q.needed} needed" + (f", {more} extra" if more > 0 else f", {-more} short" if more < 0 else "")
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
            p.drawText(r.adjusted(0, 3, 0, -18), Qt.AlignCenter, {"X": "+", "": "?"}.get(kind, kind))
            p.setFont(small)
            p.setPen(QColor(DIM))
            p.drawText(r.adjusted(0, 30, 0, -4), Qt.AlignCenter, num(self.gaps[i]))
            said = self.pauses.get(i, "")
            if said in ("R", "J") or i in self.maybe:               # a corner that says what the pause was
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
            name = review.TIMES[k]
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
        p.drawText(QRectF(0, Y(0) - 9, 40, 18), Qt.AlignRight | Qt.AlignVCenter, "even")
        for q in ([max(v)] if max(v) > 0.3 else []) + ([min(v)] if min(v) < -0.3 else []):
            p.drawText(QRectF(0, Y(q) - 9, 40, 18), Qt.AlignRight | Qt.AlignVCenter, f"{abs(q):.1f} s")
        p.drawText(QRectF(a.left(), a.bottom() + 6, a.width(), 18), Qt.AlignRight, f"{end:.1f} s from the beep")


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

    def __init__(self, parent=None, clear=True):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.b = {}
        tips = {"M": "A miss that was never made up for", "N": "Hit a no-shoot and nothing else",
                "X": "Brought no points: a make-up shot, or the miss it made up for"}
        for k, name in review.KINDS.items():
            b = QPushButton(f"{name} ({k})")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setToolTip(tips.get(k, ""))
            b.clicked.connect(lambda _=False, k=k: self.picked.emit(k))
            self.b[k] = b
            h.addWidget(b)
        if clear:
            b = QPushButton("Clear")
            b.setAutoDefault(False)
            b.clicked.connect(lambda: self.picked.emit(""))
            h.addWidget(b)
        h.addStretch(1)

    def show_kind(self, kind):
        for k, b in self.b.items():
            b.setChecked(k == kind)


class AnalysisWindow(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Analysis")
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
        self.tabs.addTab(self._review_tab(), "Review")
        self.tabs.addTab(self._what_tab(), "What if")
        self.tabs.addTab(self._compare_tab(), "Compare")
        self.over_time = JournalTab(main)
        self.tabs.addTab(scrolled(self.over_time), "Over time")
        self.tabs.currentChanged.connect(lambda i: i == 3 and self.over_time.reload())
        v.addWidget(self.tabs, 1)
        self.reload()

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
            pr.stage_name or "", f"{t.shooter.score:g} points" if hf else "", f"{t.result_time():.2f} s" if t.result_time() else "",
            f"hit factor {t.hit_factor():.4f}" if hf and t.hit_factor() else "") if x))
        self.tabs.setTabVisible(1, hf)
        self.tabs.setTabVisible(2, n > 1)
        shots = len(t.sorted_shots()) if t.beep_time is not None else 0
        self.sel = max(0, min(self.sel, shots - 1))
        self._load_review()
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
        if tab in (0, 1) and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            if k:
                self._kind(k) if tab == 0 else self._what_kind(k)
                return
            if tab == 0 and e.key() in (Qt.Key_R, Qt.Key_J):
                self._pause("R" if e.key() == Qt.Key_R else "J", toggle=True)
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
        v.addWidget(dim("Click a shot to see it in the main window, and say what it was. The letters work as keys, and "
                        "the arrows move between shots. A dashed box hasn't been marked: it shows a guess."))
        self.strip = ShotStrip()
        self.strip.clicked.connect(self._pick)
        v.addWidget(self.strip)
        self.shot_lbl = QLabel()
        v.addWidget(self.shot_lbl)
        self.kinds = Kinds()
        self.kinds.picked.connect(self._kind)
        v.addWidget(self.kinds)
        row = QHBoxLayout()
        self.pause_lbl = QLabel("The time before this shot:")
        row.addWidget(self.pause_lbl)
        self.b_pause = {}
        for k, name, tip in (("R", "Reload (R)", "A new magazine went in before this shot"),
                             ("J", "Malfunction (J)", "Something went wrong with the gun before this shot"),
                             ("-", "Neither", "Don't suggest a reload here")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=k: self._pause(k, toggle=True))
            row.addWidget(b)
            self.b_pause[k] = b
        row.addStretch(1)
        self.rounds_lbl = QLabel("Rounds in the gun")
        self.rounds = QSpinBox()
        self.rounds.setRange(0, 200)
        self.rounds.setSpecialValueText("–")
        self.rounds.setKeyboardTracking(False)
        self.rounds.setToolTip("How many rounds the gun holds from the start. It helps the app to see where a reload must have "
                               "been.")
        self.rounds.valueChanged.connect(lambda n: self._loading or self._change(
            "rounds in the gun", lambda t: setattr(t, "rounds_in_gun", n)))
        row.addWidget(self.rounds_lbl)
        row.addWidget(self.rounds)
        v.addLayout(row)
        row = QHBoxLayout()
        self.maybe_lbl = QLabel()
        self.maybe_lbl.setWordWrap(True)
        self.b_next = QPushButton("Show the next one")
        self.b_next.setAutoDefault(False)
        self.b_next.clicked.connect(self._next_maybe)
        row.addWidget(self.maybe_lbl, 1)
        row.addWidget(self.b_next)
        v.addLayout(row)
        row = QHBoxLayout()
        self.b_split, self.b_join, self.b_auto = (QPushButton(q) for q in (
            "Position starts at this shot", "Join with the position before", "Find positions again"))
        for b, fn in ((self.b_split, lambda t: review.split_at(t, self.sel)),
                      (self.b_join, lambda t: review.join_at(t, self._start_of(self.sel))), (self.b_auto, self._auto)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: self._change("positions", fn))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.agree = QLabel()
        self.agree.setWordWrap(True)
        self.b_use = QPushButton("Use the marked hits as the result")
        self.b_use.setAutoDefault(False)
        self.b_use.clicked.connect(lambda: self._change("hits from the review", review.use_as_result))
        row = QHBoxLayout()
        row.addWidget(self.agree, 1)
        row.addWidget(self.b_use)
        v.addLayout(row)
        self.place_table = table(["Position", "Shots", "Needed", "Extra", "To first shot", "Average split", "Transitions",
                                  "Shooting", "To leaving", "Hits"])
        v.addWidget(self.place_table)
        v.addWidget(QLabel("<b>Where the time went</b>"))
        self.bar = TimeBar()
        v.addWidget(self.bar)
        self.bar_note = dim()
        v.addWidget(self.bar_note)
        self.none = dim("There are no shots to go through yet. Set the beep and find or add the shots first.")
        v.addWidget(self.none)
        v.addStretch(1)
        return scrolled(w)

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
        self._change("what a shot was", lambda t: review.mark(t, i, k))
        if self.sel != i and hasattr(self.main, "show_shot"):
            self.main.show_shot(self.idx, self.track.sorted_shots()[self.sel])

    def _pause(self, k, toggle=False):
        i = self.sel
        now = review.pauses(self.track).get(i, "")
        if i:
            self._change("a reload", lambda t: review.set_pause(t, i, "" if toggle and now == k else k))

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
        QTimer.singleShot(0, lambda: self._change("shots needed", lambda t: review.need(t, k, n)))

    def _load_review(self):
        t = self.track
        now = review.places(t)
        has = bool(now)
        for q in (self.strip, self.shot_lbl, self.kinds, self.b_split, self.b_join, self.b_auto, self.agree, self.b_use,
                  self.place_table, self.bar, self.bar_note, self.pause_lbl, *self.b_pause.values(), self.rounds_lbl,
                  self.rounds, self.maybe_lbl, self.b_next):
            q.setVisible(has)
        self.none.setVisible(not has)
        if not has:
            return
        said, guess = review.marks(t), review.filled(t)
        g, rel = review.gaps(t), t.rel_shots()
        hf = scoring.is_hit_factor(self.main.project.sport)
        self.strip.show_run(guess if hf else said, g, now, [bool(k) for k in said], sel=self.sel,
                            pauses=review.pauses(t), maybe=review.maybe_reloads(t))
        i = self.sel
        what, may = review.pauses(t).get(i, ""), review.maybe_reloads(t)
        for k, b in self.b_pause.items():
            b.setChecked(what == k)
            b.setEnabled(i > 0)
        self.rounds.blockSignals(True)
        self.rounds.setValue(t.rounds_in_gun)
        self.rounds.blockSignals(False)
        done = review.reloads(t, now)
        text = []
        if done:
            text.append("Reloads: " + ", ".join(f"{num(r['time'])} s{' on the move' if r['moving'] else ''}" for r in done) + ".")
        if may:
            n = len(may)
            text.append(f"<span style='color:{TIME_COLORS['reload']}'>{n} pause{'s' if n > 1 else ''} could be a reload, marked "
                        "with a question mark.</span>")
        self.maybe_lbl.setText(" ".join(text))
        self.maybe_lbl.setVisible(bool(text))
        self.b_next.setVisible(bool(may))
        self.shot_lbl.setText(f"<b>Shot {i + 1}</b> at {num(rel[i], 3)} s, {num(g[i], 3)} s after "
                              f"{'the beep' if i == 0 else 'the one before'}")
        self.kinds.setVisible(hf)
        self.kinds.show_kind(said[i])
        start = self._start_of(i)
        self.b_split.setEnabled(i != start)
        self.b_join.setEnabled(start > 0)
        self.b_auto.setEnabled(t.place_by_hand)
        left, off = said.count(""), review.differences(t)
        self.agree.setVisible(hf)
        self.b_use.setVisible(hf and not left and bool(off))
        if left:
            self.agree.setText(f"{len(said) - left} of {len(said)} shots marked.")
        elif off:
            names = ", ".join(f"{abs(v)} {review.KINDS[k].lower()}{'s' if abs(v) != 1 else ''} too "
                              f"{'many' if v > 0 else 'few'}" for k, v in off.items())
            self.agree.setText(f"<span style='color:{COLORS['C']}'>All shots marked, but they don't match the entered result: "
                               f"{names}.</span>")
        else:
            self.agree.setText(f"<span style='color:{GOOD}'>All shots marked, and they match the result.</span>")

        at = review.limit(review.inner(t, now))
        rows, cols = [], {}
        for k, p in enumerate(now):
            f = review.place_facts(t, p, at)
            hits = "  ".join(f"{n} {'extra' if q == 'X' else q}" for q, n in f["kinds"].items())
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
                s.setToolTip("How many shots this position takes. Shots over that are extra.")
                s.valueChanged.connect(lambda n, k=k: self._needed(k, n))
                self.place_table.setCellWidget(k, 2, s)
            s.blockSignals(True)
            s.setValue(p.needed)
            s.blockSignals(False)
        self.bar.set(review.totals(t, now, at))
        self.bar_note.setText(f"Up to {num(at)} s between two shots in the same position counts as a split, more than that as "
                              "a transition. " + ("The positions come from the film." if any(p.arrive is not None for p in now)
                                                  else "You divided the positions." if t.place_by_hand else
                                                  "The positions are found from the long pauses. Correct them above if needed."))

    # ------------------------------------------------------------------ what if
    def _what_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGridLayout()
        self.hf_real, self.hf_new = QLabel(), QLabel()
        self.hf_real.setStyleSheet("font-size:26px; font-weight:bold; color:#9aa1ad")
        self.hf_new.setStyleSheet("font-size:44px; font-weight:bold; color:#d6b25e")
        g.addWidget(dim("Real run"), 0, 0)
        g.addWidget(dim("What if"), 0, 1)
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
        self.b_never = QPushButton("Never fired it")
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
        f.addRow(QLabel("<b>Change the whole run</b>"))
        self.sl = {}
        for key, name, hi, k, unit in (("split_pct", "Splits faster by", 30, 1.0, " %"),
                                       ("transition_pct", "Transitions faster by", 30, 1.0, " %"),
                                       ("move_s", "Each change of position faster by", 20, 0.1, " s"),
                                       ("first_s", "First shot faster by", 20, 0.05, " s"),
                                       ("reload_s", "Each reload standing faster by", 20, 0.1, " s")):
            s, lab = QSlider(Qt.Horizontal), QLabel()
            s.setRange(0, hi)
            lab.setMinimumWidth(52)
            h = QHBoxLayout()
            h.addWidget(s, 1)
            h.addWidget(lab)
            f.addRow(name, h)
            s.valueChanged.connect(lambda n, key=key, k=k: self._what_set(key, n * k))
            self.sl[key] = (s, lab, k, unit)
        self.sp = {}
        for key, name in (("no_shoot", "No-shoots, more or fewer"), ("procedurals", "Procedurals, more or fewer")):
            s = QSpinBox()
            s.setRange(-20, 20)
            s.valueChanged.connect(lambda n, key=key: self._what_set(key, n))
            f.addRow(name, s)
            self.sp[key] = s
        two.addWidget(left, 1)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(QLabel("<b>What gives the most</b>"))
        rv.addWidget(dim("Each change on its own. Click to try it."))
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
        for name, fn in (("Back to the real run", self._what_reset), ("Save…", self._what_save), ("Delete", self._what_delete)):
            b = QPushButton(name)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            row.addWidget(b)
            if name == "Delete":
                self.b_delete = b
        row.addStretch(1)
        row.addWidget(QLabel("Saved"))
        row.addWidget(self.saved)
        v.addLayout(row)
        v.addWidget(dim("Everything here is an estimate. Without a shot, the next one comes that much sooner; the rest of the run "
                        "is taken to go the same. Your real result is never changed."))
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
        name, ok = QInputDialog.getText(self, "Save what-if run", "Name:", text=self.w.name or "What if")
        name = name.strip()
        if ok and name:
            self.w.name = name
            row = self.w.to_dict()
            self._change("save a what-if run", lambda t: setattr(
                t, "what_ifs", [q for q in t.what_ifs if q.get("name") != name] + [row]))

    def _what_delete(self):
        name = self.saved.currentText()
        self._change("delete a what-if run", lambda t: setattr(t, "what_ifs", [q for q in t.what_ifs if q.get("name") != name]))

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
            say = "Enter the hits and find the shots first: the hit factor is needed to compare with."
        elif abs(h1 - h0) < 5e-5 and abs(t1 - t0) < 5e-4:
            say = f"{p0:g} points in {num(t0)} s. Change a shot below, or the whole run."
        else:
            col = GOOD if h1 >= h0 else BAD
            pct = f" ({num((h1 / h0 - 1) * 100, 1, ' %', True)})" if h0 > 0 else ""
            say = (f"<b style='color:{col}'>{num(h1 - h0, 2, '', True)} hit factor{pct}</b><br>{p1:g} points in {num(t1)} s, "
                   f"against {p0:g} in {num(t0)} s.")
            (c0, r0, of), (c1, r1, _) = b.standing(h0), b.standing(h1)
            if c1 is not None:
                say += f"<br>Stage result {num(c1, 1)} % instead of {num(c0, 1)} %"
                say += f", place {r1} instead of {r0} of {of} in the division." if of else "."
        self.what_say.setText(say)
        now = {i for i, (a, c) in enumerate(zip(kinds, b.kinds)) if a != c}
        self.what_strip.show_run(kinds, b.gaps, b.places, [bool(k) for k in kinds], w.never, now, self.sel)
        if self.sel < len(kinds):
            self.what_kinds.show_kind(kinds[self.sel])
        self.b_never.setChecked(self.sel in w.never)
        self.what_kinds.setEnabled(any(kinds))
        self.b_never.setEnabled(bool(kinds))
        self.what_guess.setVisible(b.guessed)
        self.what_guess.setText("You haven't marked all shots under Review, so which shot was what is partly a guess here. "
                                "That matters most for the extra shots.")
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
        self.worth.setText(f"At this hit factor an alpha instead of a charlie is worth {num(c['C'])} s, and instead of a delta "
                           f"{num(c['D'])} s. A miss costs {num(c['M'], 1)} s and a no-shoot {num(c['N'], 1)} s." if c else "")
        self.saved.clear()
        self.saved.addItem("Real run", None)
        for row in t.what_ifs:
            self.saved.addItem(row.get("name", "What if"), row)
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
        self.parts = table(["", "", "", "Gain"], 0)
        v.addWidget(self.parts)
        self.curve_lbl = QLabel("<b>Lead through the stage</b>")
        v.addWidget(self.curve_lbl)
        self.curve = Curve()
        v.addWidget(self.curve)
        self.fig_lbl = QLabel("<b>Side by side</b>")
        v.addWidget(self.fig_lbl)
        self.figures = table(["", "", "", "Difference"], 0)
        v.addWidget(self.figures)
        self.why_lbl = QLabel("<b>Why the hit factors differ</b>")
        v.addWidget(self.why_lbl)
        self.why = table(["", "Hit factor"], 0)
        v.addWidget(self.why)
        self.best = QLabel()
        self.best.setWordWrap(True)
        v.addWidget(self.best)
        self.b_copy = QPushButton("Copy as a table")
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
            self.verdict.setText("There isn't enough to compare yet.")
            self.cmp_note.setText("Both shooters need a beep, and either shots or a trace from above. Follow both shooters, or "
                                  "find the shots in both videos.")
            return
        names = [t.shooter.name() for t in c.tracks]
        self.verdict.setText(compare.sentence(c))
        note = ("Divided where both of them stood. A stop only one of them made is counted in the part where it happened."
                if c.by == "film" else "There is no trace to go by for both, so the run is divided by the shots.")
        if c.by == "film" and not all(s.shots for s in c.sides):
            note += " Shots aren't known for both, so it is compared up to the last place both arrived at."
        if self.main.aligning():
            note = "The two bays are being lined up. This will be updated when that is done. " + note
        self.cmp_note.setText(note)
        rows, cols = [], {}
        for k, p in enumerate(c.parts):
            name = p.name
            if any(p.only) and c.by == "film":
                name += "  (" + ", ".join(f"{n} stop{'s' if n > 1 else ''} more: {names[i]}" for i, n in enumerate(p.only) if n) + ")"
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
                rows.append([f"      {compare.FIELDS[key].lower()}", num(a, d, unit if a is not None else ""),
                             num(b, d, unit if b is not None else ""), ""])
        cols[(len(rows), 3)] = GOOD if c.total > 0.005 else BAD if c.total < -0.005 else DIM
        rows.append(["Together", f"{num(c.parts[-1].a[1])} s", f"{num(c.parts[-1].b[1])} s", num(c.total, 2, " s", True)])
        self.parts.setHorizontalHeaderLabels(["", names[0], names[1], f"{names[0]} gains"])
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
            rows.append([name, ta, tb, d])
        if scoring.is_hit_factor(self.main.project.sport):
            for name, fn, d in (("Hits  A / C / D / M", lambda s: f"{s.alpha} / {s.charlie} / {s.delta} / {s.mike}", None),
                                ("No-shoots and procedurals", lambda s: s.no_shoot + s.procedurals, 0),
                                ("Points", lambda s: s.score, 0)):
                a, b = (fn(t.shooter) for t in c.tracks)
                if any(t.shooter.scored_rounds or t.shooter.score for t in c.tracks):
                    rows.append([name, a if d is None else f"{a:g}", b if d is None else f"{b:g}",
                                 "" if d is None else num(a - b, 0, "", True)])
        self.figures.setHorizontalHeaderLabels(["", names[0], names[1], "Difference"])
        fill(self.figures, rows, cols)

        y = c.why() if scoring.is_hit_factor(self.main.project.sport) else None
        self.why_lbl.setVisible(True)
        self.why.setVisible(y is not None)
        if y is None:
            self.why_lbl.setText("Enter both shooters' hits to see how much is time and how much is points.")
        else:
            self.why_lbl.setText(f"<b>Why the hit factors differ</b>: {names[0]} {num(y['hf'][0])}, {names[1]} {num(y['hf'][1])}")
            rows = [["Time", num(y["time"], 2, "", True)]]
            label = {**review.TIMES, "timer": "The shot timer against the film"}
            rows += [[f"      {label[k].lower()}", num(v, 2, "", True)] for k, v in y["rows"].items()]
            rows += [["Points", num(y["points"], 2, "", True)], [f"Together, in favour of {names[0]}", num(y["gain"], 2, "", True)]]
            col = {(r, 1): GOOD if not q[1].startswith("−") else BAD for r, q in enumerate(rows)}
            fill(self.why, rows, col)
        fastest = min(c.parts[-1].a[1], c.parts[-1].b[1])
        self.best.setText(f"<b>Best of both:</b> the faster of the two in every part gives {num(c.best())} s, "
                          f"{num(fastest - c.best())} s faster than the quicker of them.")

    def _copy(self):
        out = [self.verdict.text(), ""]
        for t in (self.parts, self.figures, self.why):
            if t.isVisible() or t.rowCount():
                out.append("\t".join(t.horizontalHeaderItem(c).text() for c in range(t.columnCount())))
                out += ["\t".join(t.item(r, c).text().strip() for c in range(t.columnCount())) for r in range(t.rowCount())]
                out.append("")
        QApplication.clipboard().setText("\n".join(out))
        self.b_copy.setText("Copied")
