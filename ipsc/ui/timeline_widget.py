"""The match timeline: blocks you can drag, edges you can pull, and a playhead you can scrub.

Trimming used to be two number boxes, which say nothing about where a cut lands or how the film
reads. Here each entry is a block as wide as it is long, so the shape of the film is visible at a
glance: a stage that runs twice as long is twice as wide, and a clip you trim shrinks under the
cursor while the preview follows the playhead.

Three things happen on this strip, chosen by where the press lands:

* within a few pixels of a clip's edge - trim that end;
* anywhere else on a block - pick it up and drop it somewhere else in the order;
* on the ruler, or on empty track - move the playhead.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..i18n import tr as _tr
from .. import waveform
from ..match import KIND_CLIP, KIND_STAGE, Match
from ..match_preview import Timeline, entry_length, source_length

RULER_H = 18
PAD = 6
HANDLE = 7           # how close to an edge counts as grabbing it
MIN_LEN = 0.2        # a clip may not be trimmed shorter than this
AUDIO_H = 58         # the music lane, under the picture
LANE_GAP = 5

WAVE = QColor(96, 196, 150)
WAVE_DIM = QColor(96, 196, 150, 90)
AUDIO_BG = QColor(30, 40, 44)

COL = {KIND_STAGE: QColor(58, 94, 140), KIND_CLIP: QColor(126, 92, 46), "intro": QColor(78, 66, 110), "card": QColor(70, 84, 74)}
EDGE = {KIND_STAGE: QColor(120, 176, 232), KIND_CLIP: QColor(226, 170, 80), "intro": QColor(160, 140, 220), "card": QColor(130, 190, 140)}


class TimelineWidget(QWidget):
    """A strip of the whole match. Emits as it goes so the preview can keep up."""

    scrubbed = Signal(float)          # playhead moved to this many seconds
    starting = Signal(str)            # a drag is about to change the match: record the state NOW
    changed = Signal(str)             # the match was edited: "trim", "reorder" or "audio"
    picked = Signal(int)              # an entry was selected (index into match.entries)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.m: Optional[Match] = None
        self.tl: Optional[Timeline] = None
        self.playhead = 0.0
        self._mode = ""               # "scrub" | "trim-l" | "trim-r" | "drag"
        self._slot = None
        self._grab_dx = 0.0
        self._drop = -1
        self._sel = -1

    # ------------------------------------------------------------ contents
    def set_match(self, match: Match):
        self.m = match
        self.rebuild()

    def rebuild(self):
        self.tl = Timeline(self.m) if self.m else None
        if self.tl:
            self.playhead = max(0.0, min(self.playhead, max(0.0, self.tl.total - 0.001)))
        self.update()

    def select(self, index: int):
        self._sel = index
        self.update()

    # ------------------------------------------------------------- mapping
    def _track_rect(self) -> QRectF:
        """The picture lane. It gives up the bottom of the strip to the music."""
        top = RULER_H + 4
        bottom = self.height() - 6 - AUDIO_H - LANE_GAP
        return QRectF(PAD, top, max(1.0, self.width() - 2 * PAD), max(10.0, bottom - top))

    def _audio_rect(self) -> QRectF:
        return QRectF(PAD, self.height() - 6 - AUDIO_H,
                      max(1.0, self.width() - 2 * PAD), AUDIO_H)

    def _music_span(self):
        """(start, length, full) of the kept part of the music, all in seconds.

        length is 0.0 when there is no music, or none left after the trims, which the
        caller must treat as "draw an empty lane" rather than as an error.
        """
        a = self.m.audio if self.m else None
        if a is None or not a.path:
            return 0.0, 0.0, 0.0
        full = waveform.seconds(a.path)
        if full <= 0.0:
            return 0.0, 0.0, 0.0
        length = max(0.0, full - max(0.0, a.trim_in) - max(0.0, a.trim_out))
        return max(0.0, a.start), length, full

    def _x(self, t: float) -> float:
        r = self._track_rect()
        total = self.tl.total if (self.tl and self.tl.total > 0) else 1.0
        return r.left() + r.width() * (t / total)

    def _t(self, x: float) -> float:
        total = self.tl.total if (self.tl and self.tl.total > 0) else 1.0
        return max(0.0, min(total, self._t_raw(x)))

    def _t_raw(self, x: float) -> float:
        """Unclamped, for trimming.

        A trimmed clip's right edge sits at the end of the timeline, so clamping here would mean a
        clip could be shortened and never lengthened again - there would be nowhere further right
        to drag. The trim itself is still bounded by the source's real length.
        """
        r = self._track_rect()
        total = self.tl.total if (self.tl and self.tl.total > 0) else 1.0
        return (x - r.left()) / max(1.0, r.width()) * total

    def _slot_at(self, x: float):
        if not self.tl:
            return None
        for s in self.tl.slots:
            if self._x(s.start) - 1 <= x <= self._x(s.end) + 1:
                return s
        return None

    # -------------------------------------------------------------- drawing
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(24, 28, 34))
        if not self.tl or not self.tl.slots:
            p.setPen(QColor(130, 145, 160))
            p.drawText(self.rect(), Qt.AlignCenter,
                       _tr("Nothing in the match yet — add a stage or a clip"))
            return
        r = self._track_rect()
        self._ruler(p, r)

        for i, s in enumerate(self.tl.slots):
            x0, x1 = self._x(s.start), self._x(s.end)
            box = QRectF(x0 + 1, r.top(), max(2.0, x1 - x0 - 2), r.height())
            base, edge = COL.get(s.kind, COL[KIND_STAGE]), EDGE.get(s.kind, EDGE[KIND_STAGE])
            g = QLinearGradient(0, box.top(), 0, box.bottom())
            g.setColorAt(0.0, base.lighter(118))
            g.setColorAt(1.0, base.darker(118))
            p.setBrush(g)
            chosen = self.m and self._sel >= 0 and s.entry is not None \
                and self._sel < len(self.m.entries) and self.m.entries[self._sel] is s.entry
            p.setPen(QPen(QColor(255, 255, 255) if chosen else edge, 2.4 if chosen else 1.2))
            p.drawRoundedRect(box, 4, 4)

            if s.entry is not None and s.entry.kind == KIND_CLIP and box.width() > 22:
                p.setPen(Qt.NoPen)                      # trim handles, so the edges look grabbable
                p.setBrush(edge.lighter(130))
                for hx in (box.left() + 1, box.right() - 4):
                    p.drawRoundedRect(QRectF(hx, box.top() + 3, 3, box.height() - 6), 1.5, 1.5)

            if box.width() > 44:
                f = QFont(self.font())
                f.setPointSizeF(max(7.0, f.pointSizeF() - 0.5))
                f.setBold(True)
                p.setFont(f)
                p.setPen(QColor(248, 250, 252))
                tr = box.adjusted(7, 4, -7, -box.height() / 2)
                p.drawText(tr, Qt.AlignLeft | Qt.AlignVCenter,
                           p.fontMetrics().elidedText(s.label, Qt.ElideRight, int(tr.width())))
                f.setBold(False)
                p.setFont(f)
                p.setPen(QColor(210, 220, 232, 200))
                p.drawText(box.adjusted(7, box.height() / 2, -7, -4),
                           Qt.AlignLeft | Qt.AlignVCenter, f"{s.length:.1f} s")

        p.setPen(Qt.NoPen)                          # the transitions, as long as they are, over the cuts
        for i, s in enumerate(self.tl.slots):
            if s.join is not None:
                x0, x1 = self._x(s.start - (s.half if i else 0.0)), self._x(s.start + s.half)
                mid, w = (x0 + x1) / 2, max(9.0, x1 - x0)
                top, low = r.bottom() - 11, r.bottom() - 1
                p.setBrush(QColor(250, 220, 120, 235))
                p.drawPolygon(QPolygonF([QPointF(mid - w / 2, top), QPointF(mid + w / 2, low), QPointF(mid + w / 2, top),
                                         QPointF(mid - w / 2, low)]))

        self._audio_lane(p)

        if self._mode == "drag" and self._drop >= 0:
            slots = self.tl.slots
            x = self._x(slots[self._drop].start) if self._drop < len(slots) else self._x(self.tl.total)
            p.setPen(QPen(QColor(255, 210, 90), 3))
            p.drawLine(QPointF(x, r.top() - 2), QPointF(x, r.bottom() + 2))

        px = self._x(self.playhead)
        p.setPen(QPen(QColor(255, 80, 80), 2))
        p.drawLine(QPointF(px, 2), QPointF(px, r.bottom() + 2))
        p.setBrush(QColor(255, 80, 80))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(px, 6), 4, 4)

    def _audio_lane(self, p: QPainter):
        """The music, drawn as its own block under the picture."""
        r = self._audio_rect()
        p.setPen(Qt.NoPen)
        p.setBrush(AUDIO_BG)
        p.drawRoundedRect(r, 4, 4)

        a = self.m.audio if self.m else None
        start, length, full = self._music_span()
        f = QFont(self.font())
        f.setPointSizeF(max(6.5, f.pointSizeF() - 1.5))
        p.setFont(f)

        if length <= 0.0:
            p.setPen(QColor(110, 126, 136))
            p.drawText(r, Qt.AlignCenter,
                       _tr("No music — choose a track in the Audio tab") if not (a and a.path)
                       else _tr("That track has no sound in it"))
            return

        x0, x1 = self._x(start), self._x(start + length)
        box = QRectF(x0 + 1, r.top() + 1, max(3.0, x1 - x0 - 2), r.height() - 2)

        # repeats, so it is obvious the music carries on past its own length
        if a.loop and start + length < self.tl.total - 0.05:
            p.setPen(QPen(QColor(96, 196, 150, 70), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            t = start + length
            while t < self.tl.total - 0.02:
                end = min(self.tl.total, t + length)
                p.drawRoundedRect(QRectF(self._x(t) + 1, r.top() + 1,
                                         max(2.0, self._x(end) - self._x(t) - 2),
                                         r.height() - 2), 4, 4)
                t = end

        g = QLinearGradient(0, box.top(), 0, box.bottom())
        g.setColorAt(0.0, QColor(44, 72, 66))
        g.setColorAt(1.0, QColor(30, 54, 50))
        p.setBrush(g)
        p.setPen(QPen(QColor(96, 196, 150), 1.4))
        p.drawRoundedRect(box, 4, 4)

        # the shape of the kept part
        cols = max(1, int(box.width()))
        env = waveform.envelope(a.path)
        vals = waveform.buckets(env, cols, max(0.0, a.trim_in), length)
        mid = box.center().y() + 3
        half = max(4.0, (box.height() - 16) / 2)
        p.setPen(QPen(WAVE, 1))
        for i, v in enumerate(vals):
            h = float(v) * half
            x = box.left() + i + 0.5
            p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))

        # fades, drawn as the ramps they are
        if a.fade_in > 0.05:
            w = min(box.width(), self._x(start + min(a.fade_in, length)) - x0)
            p.setPen(QPen(QColor(255, 226, 140), 1.6))
            p.drawLine(QPointF(box.left(), box.bottom() - 2), QPointF(box.left() + w, box.top() + 2))
        if a.fade_out > 0.05:
            w = min(box.width(), x1 - self._x(start + length - min(a.fade_out, length)))
            p.setPen(QPen(QColor(255, 226, 140), 1.6))
            p.drawLine(QPointF(box.right() - w, box.top() + 2), QPointF(box.right(), box.bottom() - 2))

        if box.width() > 20:                     # grab handles on both edges
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(150, 230, 190))
            for hx in (box.left() + 1, box.right() - 4):
                p.drawRoundedRect(QRectF(hx, box.top() + 3, 3, box.height() - 6), 1.5, 1.5)

        if box.width() > 60:
            p.setPen(QColor(190, 236, 214))
            name = a.path.replace("\\", "/").rsplit("/", 1)[-1]
            cut = _tr(" · cut") if (a.trim_in > 0.05 or a.trim_out > 0.05) else ""
            p.drawText(box.adjusted(7, 2, -7, -box.height() + 14), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(f"{name}  {length:.1f} s{cut}",
                                                  Qt.ElideRight, int(box.width()) - 14))

    def _ruler(self, p: QPainter, r: QRectF):
        total = max(0.001, self.tl.total)
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300) if total / s <= 14), 600)
        p.setPen(QColor(92, 104, 120))
        f = QFont(self.font())
        f.setPointSizeF(max(6.5, f.pointSizeF() - 1.5))
        p.setFont(f)
        t = 0.0
        while t <= total:
            x = self._x(t)
            p.drawLine(QPointF(x, RULER_H - 5), QPointF(x, RULER_H))
            mm, ss = divmod(int(t), 60)
            p.drawText(QRectF(x + 2, 0, 46, RULER_H - 4), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{mm}:{ss:02d}" if total >= 60 else f"{int(t)}s")
            t += step

    # --------------------------------------------------------------- mouse
    def _hit_handle(self, x: float, slot) -> str:
        if slot is None or slot.entry is None or slot.entry.kind != KIND_CLIP:
            return ""
        if abs(x - self._x(slot.start)) <= HANDLE:
            return "trim-l"
        if abs(x - self._x(slot.end)) <= HANDLE:
            return "trim-r"
        return ""

    def _audio_hit(self, x: float) -> str:
        start, length, _ = self._music_span()
        if length <= 0.0:
            return ""
        if abs(x - self._x(start)) <= HANDLE:
            return "a-trim-l"
        if abs(x - self._x(start + length)) <= HANDLE:
            return "a-trim-r"
        if self._x(start) <= x <= self._x(start + length):
            return "a-move"
        return ""

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if not self.tl:
            return
        if not self._mode:
            if e.position().y() >= self._audio_rect().top():
                h = self._audio_hit(x)
                self.setCursor(Qt.SizeHorCursor if h.startswith("a-trim") else
                               (Qt.OpenHandCursor if h else Qt.ArrowCursor))
                return
            h = self._hit_handle(x, self._slot_at(x))
            self.setCursor(Qt.SizeHorCursor if h else
                           (Qt.OpenHandCursor if self._slot_at(x) else Qt.ArrowCursor))
            return
        if self._mode == "scrub":
            self.playhead = self._t(x)
            self.scrubbed.emit(self.playhead)
            self.update()
        elif self._mode.startswith("trim"):
            self._do_trim(x)
        elif self._mode.startswith("a-"):
            self._do_audio(x)
        elif self._mode == "drag":
            self._drop = self._drop_index(x)
            self.update()

    def mousePressEvent(self, e):
        if not self.tl or e.button() != Qt.LeftButton:
            return
        x = e.position().x()
        if e.position().y() < RULER_H:
            self._mode = "scrub"
            self.playhead = self._t(x)
            self.scrubbed.emit(self.playhead)
            self.update()
            return
        if e.position().y() >= self._audio_rect().top():
            h = self._audio_hit(x)
            if h:
                self._mode = h
                self._grab_dx = self._t_raw(x) - self._music_span()[0]
                self.setCursor(Qt.SizeHorCursor if h.startswith("a-trim") else Qt.ClosedHandCursor)
                self.starting.emit("audio")
            else:
                self._mode = "scrub"      # empty music lane still scrubs, like empty track
                self.playhead = self._t(x)
                self.scrubbed.emit(self.playhead)
            self.update()
            return
        s = self._slot_at(x)
        if s is None:
            self._mode = "scrub"
            self.playhead = self._t(x)
            self.scrubbed.emit(self.playhead)
            self.update()
            return
        if (s.entry or s.owner) is not None and self.m:
            try:
                self._sel = self.m.entries.index(s.entry or s.owner)
                self.picked.emit(self._sel)
            except ValueError:
                pass
        h = self._hit_handle(x, s)
        self._slot = s
        if h:
            self._mode = h
            self.setCursor(Qt.SizeHorCursor)
            self.starting.emit("trim")
        elif s.entry is not None:
            self._mode = "drag"
            self._drop = self.tl.slots.index(s)
            self.setCursor(Qt.ClosedHandCursor)
            self.starting.emit("reorder")
        else:
            self._mode = "scrub"          # the title card is not draggable; it is always first
            self.playhead = self._t(x)
            self.scrubbed.emit(self.playhead)
        self.update()

    def mouseReleaseEvent(self, _e):
        mode, slot, drop = self._mode, self._slot, self._drop
        self._mode, self._slot, self._drop = "", None, -1
        self.setCursor(Qt.ArrowCursor)
        if mode == "drag" and slot is not None and drop >= 0 and self.m:
            self._do_move(slot, drop)
        elif mode.startswith("a-"):
            self.changed.emit("audio")
        elif mode.startswith("trim"):
            self.changed.emit("trim")
        self.update()

    # --------------------------------------------------------------- edits
    def _do_trim(self, x: float):
        s, e = self._slot, self._slot.entry
        full = source_length(e, self.m)
        if full <= 0:
            return
        start, _ = e.span()
        end = e.trim_out if e.trim_out > start else full
        if self._mode == "trim-l":
            e.trim_in = max(0.0, min(self._t_raw(x) - s.start + start, end - MIN_LEN))
        else:
            want = self._t_raw(x) - s.start + start
            e.trim_out = max(start + MIN_LEN, min(want, full))
            if e.trim_out >= full - 1e-3:
                e.trim_out = 0.0          # back to "run to the end" rather than pinned at the end
        self.rebuild()
        self.scrubbed.emit(self.playhead)

    def _do_audio(self, x: float):
        """Move the music, or pull one of its edges.

        Pulling the left edge moves the block and cuts the same amount off the head, so
        the sound under the cursor stays where it is rather than sliding - which is what
        makes trimming feel like trimming and not like dragging.
        """
        a = self.m.audio
        start, length, full = self._music_span()
        if full <= 0.0:
            return
        t = self._t_raw(x)
        if self._mode == "a-move":
            a.start = max(0.0, t - self._grab_dx)
        elif self._mode == "a-trim-l":
            want = max(0.0, t)
            shift = want - start
            ti = max(0.0, min(a.trim_in + shift, full - a.trim_out - MIN_LEN))
            a.start = max(0.0, start + (ti - a.trim_in))
            a.trim_in = ti
        else:
            want = max(start + MIN_LEN, t)
            keep = min(want - start, full - a.trim_in)
            a.trim_out = max(0.0, full - a.trim_in - keep)
            if a.trim_out < 0.05:
                a.trim_out = 0.0          # back to "run to the end of the track"
        self.update()

    def _drop_index(self, x: float) -> int:
        """Which gap the dragged block would land in."""
        for i, s in enumerate(self.tl.slots):
            if x < (self._x(s.start) + self._x(s.end)) / 2:
                return i
        return len(self.tl.slots)

    def _do_move(self, slot, drop: int):
        try:
            frm = self.m.entries.index(slot.entry)
        except ValueError:
            return
        order = [s.entry for s in self.tl.slots if s.entry is not None]
        here = order.index(slot.entry)
        want = sum(1 for s in self.tl.slots[:drop] if s.entry is not None)      # cards aren't entries of their own
        if want > here:
            want -= 1
        if want == here:
            return
        target = self.m.entries.index(order[min(want, len(order) - 1)])
        self.m.move(frm, target)
        self.rebuild()
        self.changed.emit("reorder")
