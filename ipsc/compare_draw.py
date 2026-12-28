"""The overlay elements that compare two shooters, and the shots by position. Figures come from compare.py."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

from .i18n import N_, lower_first, named, sentence, video_language, vt as _vt
from . import compare, review, scoring
from .theme import CMP_FIELDS, PART_FIELDS

GOOD, BAD = QColor("#3DBB6C"), QColor("#E2473B")
L, R, C = Qt.AlignLeft, Qt.AlignRight, Qt.AlignHCenter


class _Pen:
    """Text in the overlay's own style, scaled, never wider than it is allowed to be."""

    def __init__(self, p, rc, s):
        from . import overlay
        self.o, self.p, self.rc, self.sty, self.s = overlay, p, rc, rc.sty, s

    def text(self, x, y, txt, px, col="text", align=L, w="b", max_w=None):
        f = self.sty.font(px * self.s, w, spacing=(1.1 * self.s if w == "sb" else 0))
        c = col if isinstance(col, QColor) else self.sty.col(col)
        return self.o.draw_text(self.p, x, y, txt, f, c, align, max_w=max_w, shrink=max_w is not None)

    def panel(self, el, x, y, w, h):
        if el.params.get("background", True):
            self.sty.fill(self.p, x, y, w, h, self.sty.col("panel"), min(26 * self.s, 0.3 * h))

    def line(self, x, y, w, a=60):
        self.p.setPen(QPen(QColor(255, 255, 255, a), max(1.0, 1.4 * self.s)))
        self.p.drawLine(QPointF(x, y), QPointF(x + w, y))


def _width(rc, el, s, standard, least):
    return max(least * s, float(el.params.get("w", standard)) * rc.region.width() * el.scale)


def _name(rc, i):
    return rc.cmp.tracks[i].shooter.name().upper()


def _colour(d, eps=0.005):
    return GOOD if d > eps else BAD if d < -eps else None


def _signed(v, d=2, unit=""):
    v = round(v, d)
    return f"{v:+.{d}f}{unit}".replace("-", "−") if v else f"{0:.{d}f}{unit}"


# ------------------------------------------------------------------ who leads
def lead(p, rc, el, s, x=None, y=None):
    c, pr = rc.cmp, el.params
    if c is None:
        return 0.0, 0.0
    label = _vt(pr.get("label", N_("LEADS NOW")))
    sub = _vt(pr.get("sub", N_("at the same place on the stage")))
    w = 340 * s
    h = (16 + (24 if label else 0) + 46 + (22 if sub else 0)) * s
    if x is None:
        return w, h
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    v, cx, at = c.lead(rc.tau), x + w / 2, y + 7 * s
    if label:
        d.text(cx, at, label, 17, "label", C, "sb", w * 0.8)
        at += 21 * s
    n = int(pr.get("decimals", 2))
    if abs(v) < 0.05:
        d.text(cx, at, _vt("EVEN"), 38, "text", C, "xb")
    else:
        i = 0 if v > 0 else 1
        who = f"{_name(rc, i)}  " if pr.get("name", True) else ""
        d.text(cx, at, f"{who}+{abs(v):.{n}f} s", 38, rc.sty.shooter(i), C, "xb", w - 24 * s)
    if sub:
        d.text(cx, at + 48 * s, sub, 15, "label", C, "sb", w * 0.86)
    return w, h


# ------------------------------------------------------------------ where the time goes
def _part_rows(c, pr):
    """(part number, figure or None) for each line of the table."""
    show = pr.get("show", ["start", "move", "place"])
    fields = pr.get("fields", PART_FIELDS)
    out = []
    for k, part in enumerate(c.parts):
        if part.kind not in show:
            continue
        out.append((k, None))
        if part.kind == "place" and any(c.shots_in(k, i) for i in (0, 1)):
            out += [(k, f) for f in fields if any(c.part_value(f, k, i) is not None for i in (0, 1))]
    return out


def parts(p, rc, el, s, x=None, y=None):
    c, pr = rc.cmp, el.params
    if c is None:
        return 0.0, 0.0
    rows, total = _part_rows(c, pr), pr.get("total", True)
    title, gains = _vt(pr.get("title", N_("WHERE THE TIME GOES"))), pr.get("gain", True)
    big, small = 33 * s, 27 * s
    w = _width(rc, el, s, 0.40, 420)
    h = 40 * s + sum(small if f else big for _, f in rows) + (42 * s if total else 0) + 12 * s
    if x is None:
        return w, h
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    t, pad = rc.tau, 20 * s
    cols = (0.60, 0.79, 1.0) if gains else (0.72, 1.0)
    at = [x + pad + q * (w - 2 * pad) for q in cols]
    first = at[0] - 0.19 * (w - 2 * pad)
    d.text(x + pad + 14 * s, y + 11 * s, title, 17, "label", L, "sb", first - x - pad - 14 * s)
    for i in (0, 1):
        d.text(at[i], y + 11 * s, _name(rc, i), 17, rc.sty.shooter(i), R, "sb", 0.18 * (w - 2 * pad))
    if gains:
        d.text(at[2], y + 11 * s, _vt(pr.get("gain_label") or N_("GAIN")), 17, "label", R, "sb", 0.18 * (w - 2 * pad))
    yy, done = y + 40 * s, 0.0
    for k, part in enumerate(c.parts):
        if all(t >= q[1] - 1e-6 for q in (part.a, part.b)):
            done += part.gain
    for k, f in rows:
        part = c.parts[k]
        if f:
            d.text(x + pad + 20 * s, yy + 1 * s, lower_first(_vt(compare.FIELDS[f]), video_language()), 21, "label", L, "b", first - x - pad - 20 * s)
            for i in (0, 1):
                v = c.part_value(f, k, i, t) if t >= (part.b if i else part.a)[0] else None
                n, unit = (0, "") if f in ("shots", "extra") else (2, " s")
                d.text(at[i], yy + 1 * s, "–" if v is None else f"{v:.{n}f}{unit}", 21, "text", R)
            yy += small
            continue
        d.text(x + pad, yy + 2 * s, named(part.name, _vt), 25, "text", L, "b", first - x - pad)
        for i in (0, 1):
            t0, t1 = part.b if i else part.a
            d.text(at[i], yy + 2 * s, "–" if t < t0 or t < 0 else f"{min(t, t1) - t0:.2f} s", 25, "text", R)
        if gains and t >= max(part.a[1], part.b[1]) - 1e-6:
            d.text(at[2], yy + 1 * s, _signed(part.gain, 2, " s"), 27, _colour(part.gain) or "text", R, "xb")
        yy += big
    if total:
        d.line(x + pad, yy + 3 * s, w - 2 * pad, 90)
        over = t >= c.end - 1e-6
        d.text(x + pad, yy + 9 * s, _vt("Together") if over else _vt("So far"), 25, "text", L, "b", first - x - pad)
        if over:
            for i in (0, 1):
                d.text(at[i], yy + 9 * s, f"{(c.parts[-1].b if i else c.parts[-1].a)[1]:.2f} s", 25, "text", R)
        if gains and t > 0:
            d.text(at[2], yy + 6 * s, _signed(done, 2, " s"), 31, _colour(done) or "text", R, "xb")
    return w, h


# ------------------------------------------------------------------ the figures you choose
def field_name(key):
    return _vt(compare.WHOLE[key]) if key in compare.WHOLE else sentence(_vt(scoring.label(key)), video_language())


def fields(p, rc, el, s, x=None, y=None):
    c, pr = rc.cmp, el.params
    keys = [k for k in pr.get("slots", CMP_FIELDS) if k]
    if c is None or not keys:
        return 0.0, 0.0
    title, row = _vt(pr.get("title", N_("SIDE BY SIDE"))), 33 * s
    w = _width(rc, el, s, 0.17, 280)
    h = 40 * s + row * len(keys) + 12 * s
    if x is None:
        return w, h
    from . import overlay
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    pad, mark = 18 * s, pr.get("mark", True)
    a, b = x + w - pad - 0.23 * (w - 2 * pad), x + w - pad
    wide = 0.22 * (w - 2 * pad)
    d.text(x + pad + 14 * s, y + 11 * s, title, 17, "label", L, "sb", a - wide - x - pad - 16 * s)
    d.text(a, y + 11 * s, _name(rc, 0), 17, rc.sty.shooter(0), R, "sb", wide)
    d.text(b, y + 11 * s, _name(rc, 1), 17, rc.sty.shooter(1), R, "sb", wide)
    ctx = []
    for i, t in enumerate(c.tracks):
        ctx.append(scoring.Ctx(t, overlay.HudState(t, rc.tau), rc.sport, rc.stage, rc.ctx.min_shots, rc.ctx.dmr_limit,
                               rc.ctx.dmr_factor))
    for n, key in enumerate(keys):
        yy, vals = y + 40 * s + n * row, []
        for i in (0, 1):
            if key in compare.WHOLE:
                vals.append(compare.whole_value(c, key, i, rc.tau))
            else:
                m = scoring.METRICS.get(key)
                txt = scoring.value(key, ctx[i]) if m and (m.live or ctx[i].st.finished) else "–"
                try:
                    vals.append((float(txt.replace("%", "").replace(" s", "")), txt))
                except ValueError:
                    vals.append((None, "–" if txt == "-" else txt))
        g = compare.gain(key, vals[0][0], vals[1][0]) if mark else None
        d.text(x + pad, yy + 2 * s, field_name(key), 22, "text", L, "b", a - wide - x - pad - 6 * s)
        for i, at in enumerate((a, b)):
            best = g is not None and abs(g) > 0.004 and (g > 0) == (i == 0)
            d.text(at, yy + 1 * s, vals[i][1].replace(" s", ""), 25, GOOD if best else "text", R, "xb", wide)
    return w, h


# ------------------------------------------------------------------ the lead as a curve
def curve(p, rc, el, s, x=None, y=None):
    c, pr = rc.cmp, el.params
    if c is None:
        return 0.0, 0.0
    w = _width(rc, el, s, 0.395, 300)
    h = max(120 * s, float(pr.get("h", 0.20)) * rc.region.height() * el.scale)
    if x is None:
        return w, h
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    title = _vt(pr.get("title", N_("LEAD THROUGH THE STAGE")))
    if title:
        d.text(x + 34 * s, y + 11 * s, title, 17, "label", L, "sb", w * 0.8)
    a = QRectF(x + 62 * s, y + (42 if title else 16) * s, w - 82 * s, h - (72 if title else 46) * s)
    end = max(c.end, 0.1)
    n = 300
    whole = [c.lead(end * i / n) for i in range(n + 1)]
    hi, lo = max(whole), min(whole)
    size = max(hi, -lo, 0.5)
    hi, lo = max(hi, 0.12 * size) * 1.08, min(lo, -0.12 * size) * 1.08

    def at(t, v):
        return QPointF(a.left() + t / end * a.width(), a.bottom() - (v - lo) / (hi - lo) * a.height())
    step = next((q for q in (0.25, 0.5, 1.0, 2.0, 5.0, 10.0) if (hi - lo) / q <= 5), 20.0)
    f = rc.sty.font(15 * s, "sb", italic=False)
    for k in range(int(lo / step) - 1, int(hi / step) + 2):
        if not lo <= k * step <= hi:
            continue
        q = at(0, k * step)
        d.line(a.left(), q.y(), a.width(), 100 if k == 0 else 34)
        d.o.draw_text(p, a.left() - 9 * s, q.y() - d.o.text_box_h(f) / 2, _vt("even") if k == 0 else f"{abs(k * step):g} s", f,
                      rc.sty.col("label"), R)
    if pr.get("parts", True):
        p.setPen(QPen(QColor(255, 255, 255, 45), max(1.0, 1.2 * s), Qt.DashLine))
        for part in c.parts[:-1]:
            q = at(max(part.a[1], part.b[1]), 0).x()
            p.drawLine(QPointF(q, a.top()), QPointF(q, a.bottom()))
    gap = 1.0 if end <= 12 else 2.0 if end <= 24 else 5.0 if end <= 60 else 10.0
    k = 0
    while k * gap <= end + 1e-6:
        if k % 2 == 0:
            d.o.draw_text(p, at(k * gap, 0).x(), a.bottom() + 3 * s, f"{k * gap:g}", f, rc.sty.col("label"), C)
        k += 1
    now = min(max(rc.tau, 0.0), end)
    if now > 0:
        line = QPainterPath(at(0, 0))
        m = max(2, int(n * now / end))
        for i in range(1, m + 1):
            t = now * i / m
            line.lineTo(at(t, c.lead(t)))
        under = QPainterPath(line)
        under.lineTo(at(now, 0))
        under.closeSubpath()
        zero = at(0, 0).y()
        for i, clip in ((0, QRectF(x, y, w, zero - y)), (1, QRectF(x, zero, w, y + h - zero))):
            col = QColor(rc.sty.shooter(i))
            p.save()
            p.setClipRect(clip, Qt.IntersectClip)
            pale = QColor(col)
            pale.setAlpha(60)
            p.fillPath(under, pale)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col, 4 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(line)
            p.restore()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(at(now, c.lead(now)), 6 * s, 6 * s)
    return w, h


# ------------------------------------------------------------------ shots by position, one for each shooter
def shots(p, rc, el, s, x=None, y=None):
    pr, t = el.params, rc.track
    now = rc.cmp.places[rc.idx] if rc.cmp is not None else review.places(t)
    if not now:
        return 0.0, 0.0
    boxes, one = pr.get("boxes", "splits"), pr.get("rows", "all") == "current"
    w = _width(rc, el, s, 0.97, 260)
    row = 60 * s
    # both shooters' boxes are as tall as each other, so that they stay side by side
    most = max(len(q) for q in rc.cmp.places) if rc.cmp is not None else len(now)
    h = row * (1 if one else most) + 10 * s
    if x is None:
        return w, h
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    rel, gaps = t.rel_shots(), review.gaps(t)
    kinds = review.marks(t) if pr.get("kinds", True) else [""] * len(rel)
    fired, said = [q <= rc.tau + 1e-9 for q in rel], review.before(t)
    here = max([k for k, q in enumerate(now) if rc.tau >= (q.arrive if q.arrive is not None else rel[q.first])] + [0])
    limit = rc.cmp.limit if rc.cmp is not None else review.limit(review.inner(t, now))
    first_x, free = x + 146 * s, w - 146 * s - 12 * s
    longest = max(q.shots for q in now)
    step = min(80 * s, free / max(1, longest))
    for k, q in enumerate(now):
        if one and k != here:
            continue
        yy = y + 5 * s + (0 if one else k * row)
        n, on = sum(fired[q.first:q.last]), k <= here and rc.tau >= 0
        d.text(x + 16 * s, yy + 3 * s, _vt("POSITION {0}", k + 1), 17, rc.color if on else "label", L, "sb", 120 * s)
        more = n - q.needed if q.needed and pr.get("needed", True) else 0
        txt = "–" if not n else _vt("{0} of {1}", n, q.needed) if q.needed and pr.get("needed", True) else \
            _vt("{0} {0|shot|shots}", n)
        d.text(x + 16 * s, yy + 21 * s, txt + (f"  +{more}" if more > 0 else ""), 26, "slow" if more > 0 else "text", L, "xb",
               122 * s)
        if boxes == "none":
            continue
        for j, i in enumerate(range(q.first, q.last)):
            if not fired[i]:
                break
            g = gaps[i] if i > q.first else rel[i] - q.arrive if q.arrive is not None and q.arrive > 0 else gaps[i]
            walk = i == q.first and i > 0 and q.arrive is None        # the time since the position before
            col = rc.sty.col("reload" if walk and said.get(i) == "R" else "gun" if walk and said.get(i) == "G" else "move" if walk else "draw") if i == q.first else rc.sty.col("reload" if said.get(i) == "R" else "gun" if said.get(i) == "G" else "fast" if review.is_split(g, limit, said.get(i, "")) else "slow" if g <= 3 * limit
                                                                     else "transition")
            if kinds[i] in ("M", "N"):
                col = BAD
            hot = max(0.0, 1 - (rc.tau - rel[i]) / 0.25)
            r = QRectF(first_x + j * step, yy + 3 * s, step - 5 * s, 49 * s)
            if boxes == "dots":
                m = min(r.width(), r.height()) * 0.26 * (1 + 0.5 * hot)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(r.center(), m, m)
                continue
            back = QColor(255, 255, 255, int(22 + 90 * hot))
            p.fillRect(r, back)
            p.fillRect(QRectF(r.left(), r.bottom() - 5 * s, r.width(), 5 * s), col)
            if said.get(i) in ("R", "J"):
                d.text(r.left() + 5 * s, yy + 4 * s, _vt("RELOAD") if said[i] == "R" else _vt("JAM"), 12, "label", L, "sb", r.width() - 8 * s)
            letter = {"X": "+"}.get(kinds[i], kinds[i])
            d.text(r.center().x() - (9 * s if letter else 0), yy + 9 * s, f"{g:.2f}", 26, "text", C, "xb",
                   r.width() * (0.62 if letter else 0.9))
            if letter:
                tone = {"A": "text", "C": "slow", "D": "slow", "X": "label"}.get(kinds[i], BAD)
                d.text(r.right() - 5 * s, yy + 6 * s, letter, 17, tone, R, "xb")
    return w, h


# ------------------------------------------------------------------ the reload, while it is news
def reload(p, rc, el, s, x=None, y=None):
    """The last reload: how long from shot to shot. Shown from the shot after it."""
    t, pr = rc.track, el.params
    all_ = review.reloads(t)
    if not all_:
        return 0.0, 0.0
    w, h = 230 * s, 96 * s
    if x is None:
        return w, h
    rel, stay = t.rel_shots(), float(pr.get("stay", 2.5))
    done = [r for r in all_ if rel[r["shot"]] <= rc.tau]
    if not done or (stay > 0 and rc.tau - rel[done[-1]["shot"]] > stay):
        return w, h
    r = done[-1]
    d = _Pen(p, rc, s)
    d.panel(el, x, y, w, h)
    name = _vt(pr.get("label", N_("RELOAD")))
    if len(all_) > 1 and pr.get("count", True):
        name += _vt(" {0} OF {1}", len(done), len(all_))
    d.text(x + 34 * s, y + 9 * s, name, 17, "label", L, "sb", w - 46 * s)
    d.text(x + 20 * s, y + 28 * s, f"{r['time']:.2f} s", 46, "text", L, "xb", w - 40 * s)
    if r["moving"] and pr.get("moving", True):
        d.text(x + w - 16 * s, y + 62 * s, _vt("ON THE MOVE"), 13, "label", R, "sb")
    return w, h
