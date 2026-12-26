"""The *Over time* tab of the analysis window: the training log."""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QMessageBox, QProgressDialog, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import journal, scoring
from .. import settings as app_settings

GOOD, BAD, DIM, LINE = "#6cc78a", "#ec5f52", "#9aa1ad", "#d6b25e"
PERIODS = (("All of it", 0), ("The last month", 31), ("The last 3 months", 92), ("The last year", 366))


def num(v, d=2, unit="", sign=False) -> str:
    if v is None:
        return "–"
    v = round(v, d)
    return f"{v if v else 0:{'+' if sign and v else ''}.{d}f}{unit}".replace("-", "−")


class Bars(QWidget):
    """What to train, the longest first."""

    H = 34

    def __init__(self):
        super().__init__()
        self.rows = []

    def set(self, rows):
        self.rows = rows
        self.setFixedHeight(max(1, len(rows)) * self.H)
        self.update()

    def paintEvent(self, _):
        if not self.rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = max(r["gain"] for r in self.rows)
        w = self.width()
        for i, r in enumerate(self.rows):
            y = i * self.H
            p.fillRect(QRectF(0, y + 2, w, self.H - 5), QColor("#23272f"))
            p.fillRect(QRectF(0, y + 2, w * r["gain"] / top, self.H - 5), QColor("#4a422b"))
            p.setPen(QColor("#e6e8ee"))
            p.drawText(QRectF(10, y, w * 0.6, self.H - 1), Qt.AlignLeft | Qt.AlignVCenter, r["name"])
            p.setPen(QColor(DIM))
            p.drawText(QRectF(w * 0.5, y, w * 0.5 - 90, self.H - 1), Qt.AlignRight | Qt.AlignVCenter,
                       f"on {r['on']} of {r['of']} stages")
            p.setPen(QColor(LINE))
            p.drawText(QRectF(w - 84, y, 74, self.H - 1), Qt.AlignRight | Qt.AlignVCenter, num(r["gain"], 1, " %", True))


class Trend(QWidget):
    """One figure, stage by stage, with the middle of each half."""

    def __init__(self):
        super().__init__()
        self.v, self.f, self.t, self.names = [], None, None, []
        self.setMinimumHeight(190)
        self.setMouseTracking(True)

    def set(self, values, names, figure, trend):
        self.v, self.names, self.f, self.t = values, names, figure, trend
        self.update()

    def _area(self):
        return QRectF(58, 10, self.width() - 70, self.height() - 34)

    def _x(self, i):
        a = self._area()
        return a.left() + (a.width() * (i + 0.5) / max(1, len(self.v)))

    def mouseMoveEvent(self, e):
        if self.v:
            i = min(range(len(self.v)), key=lambda k: abs(self._x(k) - e.position().x()))
            self.setToolTip(f"{self.names[i]}\n{num(self.v[i], self.f.digits, self.f.unit)}")

    def paintEvent(self, _):
        known = [x for x in self.v if x is not None]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        if not known:
            p.setPen(QColor(DIM))
            p.drawText(self.rect(), Qt.AlignCenter, "None of these stages has this figure.")
            return
        lo, hi = min(known), max(known)
        room = (hi - lo) * 0.15 or max(abs(hi) * 0.1, 0.5)
        lo, hi = max(0.0, lo - room), hi + room

        def y(v):
            return a.bottom() - (v - lo) / (hi - lo) * a.height()
        for k in range(4):
            v = lo + (hi - lo) * k / 3
            p.setPen(QPen(QColor("#343a45"), 1))
            p.drawLine(QPointF(a.left(), y(v)), QPointF(a.right(), y(v)))
            p.setPen(QColor(DIM))
            p.drawText(QRectF(0, y(v) - 9, 52, 18), Qt.AlignRight | Qt.AlignVCenter, num(v, self.f.digits or int(hi - lo < 5), ""))
        path, begun = QPainterPath(), False
        for i, v in enumerate(self.v):
            if v is None:
                continue
            q = QPointF(self._x(i), y(v))
            path.lineTo(q) if begun else path.moveTo(q)
            begun = True
        p.setPen(QPen(QColor(LINE), 2))
        p.drawPath(path)
        p.setBrush(QColor(LINE))
        p.setPen(Qt.NoPen)
        for i, v in enumerate(self.v):
            if v is not None:
                p.drawEllipse(QPointF(self._x(i), y(v)), 3.6, 3.6)
        if self.t:
            have = [i for i, v in enumerate(self.v) if v is not None]
            half = len(have) // 2
            tone = QColor(DIM if not self.t["sure"] else GOOD if self.t["better"] else BAD)
            p.setPen(QPen(tone, 2, Qt.DashLine))
            for part, v in ((have[:half], self.t["before"]), (have[half:], self.t["after"])):
                p.drawLine(QPointF(self._x(part[0]) - 6, y(v)), QPointF(self._x(part[-1]) + 6, y(v)))
        p.setPen(QColor(DIM))
        p.drawText(QRectF(a.left(), a.bottom() + 5, a.width(), 18), Qt.AlignLeft, "oldest")
        p.drawText(QRectF(a.left(), a.bottom() + 5, a.width(), 18), Qt.AlignRight, "latest")


class JournalTab(QWidget):
    def __init__(self, main, log=None):
        super().__init__()
        self.main, self.log = main, log or journal.Log()
        self._loading = False
        v = QVBoxLayout(self)

        def note(text=""):
            q = QLabel(text)
            q.setWordWrap(True)
            q.setStyleSheet(f"color:{DIM}")
            return q

        def button(text, fn, tip=""):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            return b
        g = QGridLayout()
        self.who, self.match, self.division, self.period = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for text, days in PERIODS:
            self.period.addItem(text, days)
        for c, (name, q) in enumerate((("Shooter", self.who), ("Match", self.match), ("Division", self.division),
                                       ("Period", self.period))):
            g.addWidget(note(name), 0, c)
            g.addWidget(q, 1, c)
            q.currentIndexChanged.connect(self._chosen)
        v.addLayout(g)
        self.head = QLabel()
        self.head.setWordWrap(True)
        self.head.setStyleSheet("font-size:15px; font-weight:bold")
        v.addWidget(self.head)

        self.l_train = QLabel("<b>What to train</b>")
        v.addWidget(self.l_train)
        self.n_train = note("How much more hit factor each change would have given on average, one at a time. An estimate, worked "
                            "out the same way as under What if.")
        v.addWidget(self.n_train)
        self.bars = Bars()
        v.addWidget(self.bars)

        self.l_habits = QLabel("<b>Habits</b>")
        v.addWidget(self.l_habits)
        self.habits = QLabel()
        self.habits.setWordWrap(True)
        v.addWidget(self.habits)

        row = QHBoxLayout()
        self.l_trend = QLabel("<b>Over time</b>")
        self.figure = QComboBox()
        for k, f in journal.FIGURES.items():
            self.figure.addItem(f.name, k)
        self.figure.currentIndexChanged.connect(self._figure)
        row.addWidget(self.l_trend)
        row.addWidget(self.figure)
        row.addStretch(1)
        v.addLayout(row)
        self.trend = Trend()
        v.addWidget(self.trend)
        self.n_trend = note()
        v.addWidget(self.n_trend)

        v.addWidget(QLabel("<b>Stages in the log</b>"))
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Date", "Match", "Stage", "Hit factor", "Of winner", "Alphas", "Shots", "Marked"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setMinimumHeight(210)
        self.table.itemDoubleClicked.connect(self._double)
        self.table.itemChanged.connect(self._date_typed)
        v.addWidget(self.table)
        v.addWidget(note("Double-click a stage to open it, or its date to change it. A date is taken from the film when the stage is "
                         "first added."))
        row = QHBoxLayout()
        row.addWidget(button("Add this stage", self._add_this, "The stage that is open now"))
        row.addWidget(button("Read saved stages…", self._read, "Every saved stage in a folder, and in the folders inside it"))
        row.addWidget(button("Remove", self._remove, "Takes the chosen stages out of the log. The stages themselves are not "
                                                     "touched"))
        self.b_join = button("Same person as…", self._join, "For a shooter whose name has been written in two ways")
        row.addWidget(self.b_join)
        row.addStretch(1)
        v.addLayout(row)
        self.auto = QCheckBox("Add stages by themselves when I save or export them")
        self.auto.setChecked(app_settings.get().log_stages)
        self.auto.toggled.connect(self._auto)
        v.addWidget(self.auto)
        v.addWidget(note("The log is a file on this computer and is sent nowhere. It holds the figures, not the films."))
        v.addStretch(1)

    # ------------------------------------------------------------------ choosing
    def reload(self, who: str = ""):
        """Fill in the choices anew, keeping what was chosen."""
        self._loading = True
        was = who or self.who.currentData()
        self.who.clear()
        people = self.log.people()
        for w, name, n in people:
            self.who.addItem(f"{name}  ({n})", w)
        self.who.setCurrentIndex(max(0, self.who.findData(was)) if people else -1)
        self._fill_choices()
        self._loading = False
        self._show()

    def _fill_choices(self):
        mine = self.log.of(self.who.currentData() or "")
        for box, all_, values in ((self.match, "All matches", {e.match for e in mine if e.match}),
                                  (self.division, "All divisions", {e.division for e in mine if e.division})):
            was = box.currentData()
            box.clear()
            box.addItem(all_, "")
            for q in sorted(values):
                box.addItem(q, q)
            box.setCurrentIndex(max(0, box.findData(was)))

    def _chosen(self, _=0):
        if self._loading:
            return
        if self.sender() is self.who:
            self._loading = True
            self._fill_choices()
            self._loading = False
        self._show()

    def entries(self):
        days = self.period.currentData() or 0
        since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat() if days else ""
        return self.log.of(self.who.currentData() or "", self.match.currentData() or "", self.division.currentData() or "", since)

    # ------------------------------------------------------------------ showing
    def _show(self):
        es = self.shown = self.entries()
        self.b_join.setEnabled(self.who.count() > 1)
        n = len(es)
        for q in (self.l_train, self.n_train, self.bars, self.l_habits, self.habits, self.l_trend, self.figure, self.trend,
                  self.n_trend):
            q.setVisible(n > 0)
        if not n:
            self.head.setText("The log is empty. Read the stages you have already saved, or add the one that is open."
                              if not self.log.entries else "No stages with these choices.")
        else:
            matches = len({e.match for e in es if e.match})
            shots = sum(len(e.shots) for e in es)
            self.head.setText(f"{n} stage{'s' if n > 1 else ''}, {matches} match{'es' if matches != 1 else ''}, {shots} shots")
        rows = journal.to_train(es)
        self.bars.set(rows[:7])
        if n and not rows:
            self.n_train.setText("Enter the hits for some stages, and this shows what would have given the most.")
        elif n:
            few = " So far it rests on few stages, so take it as a hint." if rows[0]["of"] < 5 else ""
            self.n_train.setText("How much more hit factor each change would have given on average, one at a time. An estimate, "
                                 "worked out the same way as under What if." + few)
        self._habits(es)
        self._table(es)
        self._figure()

    def _habits(self, es):
        h = journal.habits(es)
        if not h["enough"]:
            self.habits.setText(
                f"<span style='color:{DIM}'>Mark what every shot was under Review, on more stages, and the habits show here. "
                f"It takes at least {journal.MIN_STAGES} stages and {journal.MIN_SHOTS} shots; so far there are {h['stages']} and "
                f"{h['shots']}.</span>")
            return
        out = [f"• {journal.say(r)}" for r in h["found"]]
        if not out:
            out = ["Nothing stands out so far."]
        if h["even"]:
            out.append(f"<span style='color:{DIM}'>No clear difference: " + "; ".join(
                f"{r['name']}{', extra shots' if r['what'] == 'extra' else ''} ({r['share']:.0f} % against {r['other']:.0f} %)"
                for r in h["even"]) + ".</span>")
        out.append(f"<span style='color:{DIM}'>From {h['stages']} stages where every shot has been marked, {h['shots']} shots.</span>")
        self.habits.setText("<br>".join(out))

    def _figure(self, _=0):
        if self._loading:
            return
        key = self.figure.currentData()
        f, es = journal.FIGURES[key], self.shown
        values = [journal.figures(e)[key] for e in es]
        t = journal.trend(values, key)
        self.trend.set(values, [f"{e.date}  {e.match}  {e.title}" for e in es], f, t)
        if t is None:
            text = "With at least six stages, the later half is compared with the earlier one."
        else:
            u = lambda v: num(v, max(1, f.digits), f.unit)                     # noqa: E731
            text = f"Earlier half {u(t['before'])}, later half {u(t['after'])}. "
            text += ("Clearly better." if t["better"] else "Clearly worse.") if t["sure"] else "No clear change."
        if not f.alike:
            text += " This depends a lot on the stage, so read it over many stages."
        self.n_trend.setText(text)

    def _table(self, es):
        self._loading = True
        self.table.setRowCount(len(es))
        for r, e in enumerate(reversed(es)):
            f = journal.figures(e)
            done = sum(bool(k) for k in e.marks)
            row = [e.date, e.match, e.title, num(f["hf"]), num(f["hf_pct"], 1, " %"), num(f["alpha_pct"], 0, " %"),
                   str(len(e.shots)), "all" if done == len(e.marks) and done else f"{done} of {len(e.marks)}" if done else "–"]
            for c, v in enumerate(row):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, e.id)
                it.setTextAlignment((Qt.AlignLeft if c < 3 else Qt.AlignRight) | Qt.AlignVCenter)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | (Qt.ItemIsEditable if c == 0 else Qt.NoItemFlags))
                self.table.setItem(r, c, it)
        self._loading = False

    # ------------------------------------------------------------------ doing
    def _save(self, who=""):
        try:
            self.log.save()
        except OSError as e:
            QMessageBox.warning(self, "Training log", f"The log could not be saved:\n{e}")
        self.reload(who)

    def _add_this(self):
        pr = self.main.project
        if not pr:
            return
        if not any(journal.entry_of(pr, t) for t in pr.tracks[:self.main.n_tracks()]):
            why = "" if scoring.is_hit_factor(pr.sport) else " It is for sports scored by hit factor."
            QMessageBox.information(self, "Training log", "This stage can't go in the log yet. It needs the shooter's name, the "
                                                          "beep, and at least three shots." + why)
            return
        self.log.add_project(pr, getattr(self.main, "project_path", "") or "", by_hand=True)
        self._save(self.log.person(journal.who_is(pr.tracks[0].shooter)))

    def _read(self):
        folder = QFileDialog.getExistingDirectory(self, "Folder with saved stages")
        if not folder:
            return
        box = QProgressDialog("Reading stages…", "Cancel", 0, 1000, self)
        box.setWindowModality(Qt.WindowModal)
        box.setMinimumDuration(300)

        def step(v, name):
            box.setValue(int(v * 1000))
            box.setLabelText(name)
        changed, seen = self.log.read_folder(folder, step, box.wasCanceled)
        box.close()
        self._save()
        QMessageBox.information(self, "Training log",
                                f"{seen} saved stage{'s' if seen != 1 else ''} found, {changed} run{'s' if changed != 1 else ''} "
                                "added or brought up to date.\n\nStages without a name, a beep or at least three shots are left out.")

    def _ids(self):
        return {self.table.item(i.row(), 0).data(Qt.UserRole) for i in self.table.selectionModel().selectedRows()}

    def _remove(self):
        ids = self._ids()
        if ids and QMessageBox.question(self, "Training log", f"Take {len(ids)} stage{'s' if len(ids) != 1 else ''} out of the "
                                        "log? The saved stages are not touched.") == QMessageBox.Yes:
            self.log.remove(ids)
            self._save()

    def _join(self):
        me = self.who.currentData()
        others = [(w, name) for w, name, _ in self.log.people() if w != me]
        if not me or not others:
            return
        name, ok = QInputDialog.getItem(self, "Same person as", "This is the same person as:", [n for _, n in others], 0, False)
        if ok:
            into = next(w for w, n in others if n == name)
            self.log.join(me, into)
            self._save(into)

    def _double(self, it):
        if it.column() == 0:
            return                                          # the date is being edited
        e = self.log.entries.get(it.data(Qt.UserRole))
        if e is None:
            return
        if not e.path or not os.path.isfile(e.path):
            QMessageBox.information(self, "Training log", "The saved stage isn't where it was, or was never saved. Its figures are "
                                                          "still in the log.")
            return
        self.main.open_stage_file(e.path)

    def _date_typed(self, it):
        if self._loading or it.column() != 0:
            return
        e = self.log.entries.get(it.data(Qt.UserRole))
        try:
            e.date = datetime.date.fromisoformat(it.text().strip()).isoformat()
        except (ValueError, AttributeError):
            self._loading = True
            it.setText(e.date if e else "")
            self._loading = False
            return
        self._save()

    def _auto(self, on):
        s = app_settings.get()
        s.log_stages = bool(on)
        s.save()
