"""The Transitions tab: what the time between two targets went to, measured in a head camera video.

The user points the gun out once. Then each transition is measured, and shown as a bar in three parts
with the pictures from the two moments beside it, so that it can be seen whether they are right. A
moment that is wrong is dragged to where it belongs.
"""
from __future__ import annotations

import copy
import os
import threading

import cv2
import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import aim, aimed, applog, review, settings as app_settings
from ..i18n import N_, tr as _tr
from ..media import grab_strip, probe
from ..models import CAMERA_HUD, camera_of
from .aimed_view import MARK, TargetPicture

COLORS = {"leave": "#6cc78a", "move": "#d6b25e", "hold": "#5fa8e6"}
DIM = "#9aa1ad"


def pixmap(img, w: int) -> QPixmap:
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    q = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
    return QPixmap.fromImage(q).scaledToWidth(w, Qt.SmoothTransformation)


class PointOut(QDialog):
    """A picture from just before a shot, to click on the gun in."""

    WIDE = 860

    def __init__(self, track, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Where is the gun?"))
        self.path, self.shots = track.video_path, track.sorted_shots()
        self.i, self.spot, self.img = 0, None, None
        v = QVBoxLayout(self)
        q = QLabel(_tr("Click on the back of the gun, or on the red dot sight if there is one. If the gun is hard to see here, "
                       "take another shot."))
        q.setWordWrap(True)
        v.addWidget(q)
        self.pic = QLabel()
        self.pic.setCursor(Qt.CrossCursor)
        self.pic.setMinimumSize(self.WIDE, 200)
        self.pic.mousePressEvent = self._click
        v.addWidget(self.pic)
        self.metal = QCheckBox(_tr("Look for steel too (takes about twice as long)"))
        self.metal.setToolTip(_tr("Finds poppers and plates by seeing them fall after the shot"))
        self.metal.setChecked(app_settings.get().look_for_steel)
        v.addWidget(self.metal)
        row = QHBoxLayout()
        self.lbl = QLabel()
        for text, d in ((_tr("◀ Previous shot"), -1), (_tr("Next shot ▶"), 1)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, d=d: self.go(self.i + d))
            row.addWidget(b)
        row.addWidget(self.lbl)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText(_tr("Measure"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        v.addLayout(row)
        old = list(track.gun_spot)
        if len(old) == 3 and self.shots:
            self.i = min(range(len(self.shots)), key=lambda k: abs(self.shots[k] - old[0]))
            if abs(self.shots[self.i] - old[0]) < aim.SAME:
                self.spot = (old[1], old[2])
        self.go(self.i, keep=True)

    def go(self, i, keep=False):
        if not 0 <= i < len(self.shots):
            return
        self.i = i
        if not keep:
            self.spot = None
        self.img = aim.picture(self.path, self.shots[i])
        self.lbl.setText(_tr("Shot {0} of {1}", i + 1, len(self.shots)))
        self._show()

    def _show(self):
        self.ok.setEnabled(self.spot is not None and self.img is not None)
        if self.img is None:
            self.pic.setText(_tr("Couldn't read frames here."))
            return
        pm = pixmap(self.img, self.WIDE)
        if self.spot:
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            c = QPointF(self.spot[0] * self.WIDE, self.spot[1] * self.WIDE)
            for col, w in (("#000000", 5), ("#ff4fd8", 2.5)):
                p.setPen(QPen(QColor(col), w))
                p.drawEllipse(c, 26, 26)
            p.end()
        self.pic.setPixmap(pm)
        self.pic.setFixedSize(pm.size())

    def _click(self, e):
        if self.img is not None:
            self.spot = (e.position().x() / self.WIDE, e.position().y() / self.WIDE)
            self._show()

    def value(self):
        app_settings.get().look_for_steel = self.metal.isChecked()
        app_settings.get().save()
        return [self.shots[self.i], round(self.spot[0], 4), round(self.spot[1], 4)]


class Bar(QWidget):
    """One transition from shot to shot, with a handle at each of the two moments."""

    moved = Signal(float, float)            # seconds from the first shot, when a handle is let go

    def __init__(self, parent=None):
        super().__init__(parent)
        self.total, self.a, self.b, self.grab_ = 0.0, None, None, 0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(500, 64)

    def set(self, total, a, b):
        self.total, self.a, self.b, self.grab_ = total, a, b, 0
        self.update()

    def _x(self, t):
        return 12 + (self.width() - 24) * t / max(1e-6, self.total)

    def _t(self, x):
        return min(self.total, max(0.0, (x - 12) / max(1, self.width() - 24) * self.total))

    def paintEvent(self, _):
        if not self.total:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top, high = 20, 26
        known = self.a is not None
        parts = (("leave", 0, self.a), ("move", self.a, self.b), ("hold", self.b, self.total)) if known else ()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#3a3f48"))
        p.drawRect(QRectF(self._x(0), top, self._x(self.total) - self._x(0), high))
        for k, u, v in parts:
            r = QRectF(self._x(u), top, self._x(v) - self._x(u), high)
            p.fillRect(r, QColor(COLORS[k]))
            if r.width() > 38:
                p.setPen(QColor("#12110e"))
                p.drawText(r, Qt.AlignCenter, f"{v - u:.2f}")
        p.setPen(QColor(DIM))
        p.drawText(QRectF(self._x(0), 0, 200, 18), Qt.AlignLeft | Qt.AlignVCenter, _tr("Shot"))
        p.drawText(QRectF(self._x(self.total) - 200, 0, 200, 18), Qt.AlignRight | Qt.AlignVCenter, _tr("Next shot"))
        for t in (self.a, self.b) if known else ():
            x = self._x(t)
            p.setPen(QPen(QColor("#12110e"), 4))
            p.drawLine(QPointF(x, top - 4), QPointF(x, top + high + 4))
            p.setPen(QPen(QColor("#f2efe6"), 2))
            p.drawLine(QPointF(x, top - 4), QPointF(x, top + high + 4))
            p.setPen(QPen(QColor("#12110e"), 1.5))
            p.setBrush(QColor("#f2efe6"))
            p.drawEllipse(QPointF(x, top + high + 8), 6, 6)

    def _near(self, x):
        if self.a is None:
            return 0
        da, db = abs(x - self._x(self.a)), abs(x - self._x(self.b))
        if min(da, db) > 14:
            return 0
        return (1 if x < self._x(self.a) else 2) if abs(da - db) < 1 else 1 if da < db else 2

    def mousePressEvent(self, e):
        if self.a is None and self.total:                # not measured: a click puts the handles there to begin with
            self.a, self.b = self.total / 3, 2 * self.total / 3
        self.grab_ = self._near(e.position().x())
        self.update()

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if not self.grab_:
            self.setCursor(Qt.SizeHorCursor if self._near(x) else Qt.ArrowCursor)
            return
        t = self._t(x)
        if self.grab_ == 1:
            self.a = min(t, self.b)
        else:
            self.b = max(t, self.a)
        self.update()

    def mouseReleaseEvent(self, _):
        if self.grab_:
            self.grab_ = 0
            self.moved.emit(self.a, self.b)


class _Pictures(QObject):
    ready = Signal(int, int, object)

    def get(self, n, which, path, t, fps):
        def job():
            try:
                fr = grab_strip(path, t, fps, 0, 0, (0.0, 0.0, 1.0, 1.0), 640)
                self.ready.emit(n, which, fr[0][1] if fr else None)
            except Exception:  # noqa: BLE001                 # the window may be gone, or the file
                applog.quiet("the picture of a transition couldn't be read")
        threading.Thread(target=job, daemon=True).start()


class AimTab(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.worker, self.rows, self.turn, self.sel_shot = win, None, [], 0, None
        self.filling = False
        v = QVBoxLayout(self)
        self.info = QLabel(_tr("Each transition in three parts: how long you stay on the target after the last shot, how long the gun is on "
                               "its way, and how long it is still before you fire. And how long the aim was on the target. Measured by "
                               "following the gun in a head camera video, from the beep to the last shot."))
        self.info.setWordWrap(True)
        self.info.setStyleSheet(f"color:{DIM}")
        v.addWidget(self.info)
        row = QHBoxLayout()
        self.go = QPushButton(_tr("Measure aim and transitions…"))
        self.go.setAutoDefault(False)
        self.go.clicked.connect(self.start)
        self.stop = QPushButton(_tr("Cancel"))
        self.stop.setAutoDefault(False)
        self.stop.clicked.connect(self.cancel)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.state = QLabel()
        for w in (self.go, self.stop, self.bar, self.state):
            row.addWidget(w)
        row.addStretch(1)
        v.addLayout(row)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        v.addWidget(self.summary)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([_tr("Shots"), _tr("Time"), *(_tr(n) for n in aim.PARTS.values()), _tr("Aim on target"), _tr("Target size"), ""])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self.table.setMinimumHeight(190)
        self.table.itemSelectionChanged.connect(self._picked)
        v.addWidget(self.table, 1)
        self.one = Bar()
        self.one.moved.connect(self._by_hand)
        v.addWidget(self.one)
        row = QHBoxLayout()
        self.pics = []
        for name in (_tr("Leaves the target"), _tr("On the next target")):
            c = QVBoxLayout()
            t = QLabel(name)
            t.setAlignment(Qt.AlignCenter)
            p = QLabel()
            p.setAlignment(Qt.AlignCenter)
            p.setMinimumSize(320, 180)
            c.addWidget(t)
            c.addWidget(p)
            row.addLayout(c)
            self.pics.append((t, p))
        c = QVBoxLayout()
        t = QLabel(_tr("At the shot"))
        t.setAlignment(Qt.AlignCenter)
        self.shot = TargetPicture(360, close=False)
        self.shot.clicked.connect(lambda x, y: self.sel_shot is not None and self.win.aimed_at(self.sel_shot, (x, y)))
        c.addWidget(t)
        c.addWidget(self.shot, 0, Qt.AlignCenter)
        row.addLayout(c)
        self.pics.append((t, self.shot))
        v.addLayout(row)
        self.hint = QLabel(_tr("Drag the handles if a moment is wrong. The pictures follow."))
        self.hint.setStyleSheet(f"color:{DIM}")
        v.addWidget(self.hint)
        self.loader = _Pictures()
        self.loader.ready.connect(self._picture)
        self._running(False)

    # ------------------------------------------------------------------ measuring
    def _running(self, on):
        self.go.setVisible(not on)
        self.stop.setVisible(on)
        self.bar.setVisible(on)
        self.state.setVisible(on)

    def can(self) -> bool:
        t = self.win.track
        return camera_of(self.win.main.project, t) == CAMERA_HUD and t.beep_time is not None and len(t.sorted_shots()) >= 4

    def start(self):
        t = self.win.track
        if self.worker or t is None:
            return
        d = PointOut(t, self)
        if d.exec() != QDialog.Accepted or not d.spot:
            return
        self.measure(d.value())

    def measure(self, spot):
        from .main_window import Worker
        t = self.win.track
        shots, pairs, path = t.sorted_shots(), aim.wanted(t), t.video_path
        self.target = (self.win.main.project, self.win.idx, path, list(spot))
        old, beep = copy.deepcopy(t.aimed), t.beep_time
        known, metal = aimed.usual(t), app_settings.get().look_for_steel
        self.worker = Worker(lambda prog, stop: aimed.measure(path, shots, beep, pairs, spot, old, prog, stop, known, metal))
        self.worker.progress.connect(lambda x, m: (self.bar.setValue(int(1000 * x)), self.state.setText(m)))
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.win.main.workers.append(self.worker)
        self.bar.setValue(0)
        self.state.setText("")
        self._running(True)
        self.worker.start()

    def cancel(self):
        if self.worker:
            self.worker.cancelled = True

    def _end(self):
        w, self.worker = self.worker, None
        self._running(False)
        if w in self.win.main.workers:
            self.win.main.workers.remove(w)
        w.wait(3000)

    def _failed(self, text):
        self._end()
        QMessageBox.warning(self, _tr("Transitions"), _tr("The transitions couldn't be measured.") + "\n\n" + text.split("\n")[0])

    def _done(self, found):
        self._end()
        project, idx, path, spot = self.target
        tracks = self.win.main.project.tracks if self.win.main.project else []
        # Another stage may have been opened meanwhile, or this one edited: then it belongs to nothing here.
        if not found or idx >= len(tracks) or tracks[idx].video_path != path:
            return
        phases, rows, off = found
        why = {w: sum(p.why == w for p in phases) for w in sorted({p.why for p in phases if p.why})}
        applog.did("aim measured", shots=len(tracks[idx].shots), targets=sum(r["pick"] >= 0 for r in rows), transitions=len(phases),
                   not_split=why or 0, steel=sum(bool(r.get("down")) for r in rows))
        if not rows:
            applog.warn("the gun couldn't be recognised from shot to shot in %s", os.path.basename(path))
            QMessageBox.information(self, _tr("Transitions"), _tr(
                "The gun couldn't be recognised from shot to shot in this video. Try again and point it out at a shot where it "
                "is easy to see."))
            return
        self.win.main.begin_edit(N_("aim and transitions measured"))
        tracks[idx].gun_spot = spot
        aim.keep(tracks[idx], phases)
        tracks[idx].aimed, tracks[idx].aim_off = rows, list(off)
        aimed.remember(tracks[idx])
        self.win.main.refresh()

    # ------------------------------------------------------------------ showing
    def load(self):
        t = self.win.track
        hud = camera_of(self.win.main.project, t) == CAMERA_HUD
        want = aim.wanted(t)
        self.go.setEnabled(self.can())
        got, seen = (aim.of(t), aimed.of(t)) if hud else ({}, {})
        self.seen = seen
        self.rows = [(j, got.get(j)) for _, j in want] if got or seen else []
        parts = [p for _, p in self.rows if p]
        ok = [p for p in parts if p.ok]
        self.go.setText(_tr("Measure again…") if got or seen else _tr("Measure aim and transitions…"))
        if not hud:
            text = _tr("This only works with a head camera. From above, the gun is too small to follow.")
        elif not want and len(t.sorted_shots()) >= 4:
            text = _tr("There are no transitions in this run.")
        elif len(t.sorted_shots()) < 4:
            text = _tr("At least four shots are needed.")
        elif not got and not seen:
            text = _tr("{0} transitions to measure. It takes a few seconds for each.", len(want))
        else:
            text = self._words(ok, len(want))
            on = list(aimed.first_ones(t, seen).values())
            if len(on) >= aim.ENOUGH:
                text += "<br>" + f"<span style='color:{MARK}'>■</span> " + _tr("From the aim coming onto a new target to the shot: usually <b>{0:.2f} s</b>.",
                                                                              float(np.median(on)))
        self.summary.setText(text)
        shots = t.sorted_shots()
        self.filling = True
        self.table.setRowCount(len(self.rows))
        want_ = aim.expected(ok) if len(ok) >= aim.ENOUGH else None
        for r, (j, p) in enumerate(self.rows):
            cells = [f"{j} → {j + 1}", f"{shots[j] - shots[j - 1]:.2f} s"]
            cells += [f"{getattr(p, k):.2f} s" for k in aim.PARTS] if p and p.ok else ["–"] * 3
            q = seen.get(j)
            cells += ["–" if q is None or q.held is None else _tr("all the time") if q.whole else f"{q.held:.2f} s",
                      (_tr(review.TARGETS.get(q.kind, "Steel")) + ", " if q.kind in review.STEEL else "") + f"{100 * q.size:.1f} %" if q and q.size else "–"]
            note = _tr("Not measured yet") if p is None else _tr(aim.WHY[p.why]) if p.why else _tr("Put right by hand") if p.by_hand else ""
            for c, s in enumerate(cells + [note]):
                it = QTableWidgetItem(s)
                if c == 7:
                    it.setForeground(QColor(DIM))
                k = list(aim.PARTS)[c - 2] if 2 <= c <= 4 else None
                w = want_(p, k) if k and p and p.ok and want_ else None
                if w is not None and getattr(p, k) > w + max(0.05, 0.4 * w):
                    it.setForeground(QColor("#ec7f6f"))
                    it.setToolTip(_tr("{0:.2f} s would be usual for you here", w))
                if c == 6:
                    it.setToolTip(_tr("How wide the target is in the picture. A smaller one is further away, or a smaller target."))
                self.table.setItem(r, c, it)
        self.filling = False
        show = bool(self.rows)
        self.table.setVisible(show)
        for w in (self.one, self.hint, *(q for pair in self.pics for q in pair)):
            w.setVisible(show)
        if show:
            r = next((n for n, (j, _) in enumerate(self.rows) if j == self.sel_shot), None)
            if r is None:
                r = next((n for n, (_, p) in enumerate(self.rows) if p and p.ok), 0)
            self.filling = True
            self.table.selectRow(r)
            self.filling = False
            self._show(r)

    @staticmethod
    def _words(ok, n):
        if not ok:
            return _tr("None of the {0} transitions could be measured. The table says why.", n)
        mid = aim.usual(ok)
        head = _tr("Measured {0} of {1} transitions. Usual times: ", len(ok), n) if len(ok) < n else _tr("All {0} transitions measured. Usual times: ", n)
        text = head + " · ".join(f"<span style='color:{COLORS[k]}'>■</span> {_tr(name)} <b>{mid[k]:.2f} s</b>" for k, name in aim.PARTS.items())
        win = aim.to_win(ok)
        if not win:
            return text + "<br>" + _tr("With so few it's too early to say what is usual for you.")
        k = max(win, key=win.get)
        if win[k] >= 0.10:
            text += "<br>" + _tr("Most to win here: <b>{0}</b>. If the slow ones had been like your usual ones, the run would have "
                                 "been {1:.2f} s shorter.", _tr(aim.PARTS[k]), win[k])
        else:
            text += "<br>" + _tr("The transitions are even: no part stands out as slow in some of them.")
        return text

    def _picked(self):
        r = self.table.currentRow()
        if self.filling or not 0 <= r < len(self.rows):
            return
        self.sel_shot = self.rows[r][0]
        self._show(r)
        t = self.win.track
        p = self.rows[r][1]
        self.win.main.show_shot(self.win.idx, p.b - p.hold if p and p.ok else t.sorted_shots()[self.sel_shot - 1])

    def _show(self, r):
        j, p = self.rows[r]
        shots = self.win.track.sorted_shots()
        a, b = shots[j - 1], shots[j]
        self.one.set(b - a, p.leave if p and p.ok else None, b - a - p.hold if p and p.ok else None)
        self.turn += 1
        self.shot.show_shot(self.win.track, j, self.seen)
        for which, (_, lab) in enumerate(self.pics[:2]):
            lab.clear()
            if p and p.ok:
                path = self.win.track.video_path
                self.loader.get(self.turn, which, path, a + p.leave if which == 0 else b - p.hold, float(probe(path).fps or 30.0))
        self.hint.setText(_tr("Drag the handles if a moment is wrong. The pictures follow.") if p and p.ok else
                          _tr("Click the bar to put the two moments in by hand."))

    def _picture(self, n, which, img):
        if n == self.turn and img is not None:
            self.pics[which][1].setPixmap(pixmap(img, 360))

    def _by_hand(self, u, v):
        r = self.table.currentRow()
        if not 0 <= r < len(self.rows):
            return
        j = self.sel_shot = self.rows[r][0]
        a = self.win.track.sorted_shots()[j - 1]
        self.win._change(N_("transition put right"), lambda t: aim.by_hand(t, j, a + u, a + v))
