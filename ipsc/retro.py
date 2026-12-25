"""One shooter's first name turns the whole overlay into something from 1993.

Not in the help, the settings or the changelog on purpose. Everything it draws and plays comes out
of the game's own file: the user's copy if there is one on the computer (see retro_wad), and
otherwise Freedoom's.
"""
from __future__ import annotations

import random
from functools import lru_cache
from typing import List, Optional, Tuple

import cv2
import numpy as np

from . import follow, retro_wad as W, scoring
from .models import LAYOUT_GHOST, MODE_HUD, MODE_SBS

NAME = "doomguy"
LINES = 216                 # 1080 / 5: every pixel of the game is five of ours
BAR = 32
TIC = 1 / 35.0


def is_him(track) -> bool:
    return (track.shooter.first_name or "").strip().lower().replace(" ", "") == NAME


def on(project) -> bool:
    n = 2 if project.mode == MODE_SBS else 1
    try:
        return any(is_him(t) for t in project.tracks[:n]) and W.has("STBAR")
    except (OSError, ValueError):
        return False


# --- drawing on the small picture ----------------------------------------------------------
def _put(img, name, x, y, times=1):
    """A picture where the game would draw it: its own offsets count."""
    p, left, top = W.picture(name)
    _paste(img, p, x - left * times, y - top * times, times)


def _paste(img, p, x, y, times=1):
    if times > 1:
        p = np.repeat(np.repeat(p, times, 0), times, 1)
    H, Wd = img.shape[:2]
    h, w = p.shape[:2]
    x, y = int(x), int(y)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(Wd, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    q = p[y0 - y:y1 - y, x0 - x:x1 - x]
    m = q[..., 3] > 0
    img[y0:y1, x0:x1][m] = q[..., :3][m]


_PLAIN = str.maketrans("–—’‘“”×", "--''\"\"X")
_DOTS = {"Å": ("A", 1), "Ä": ("A", 2), "Ö": ("O", 2), "Ü": ("U", 2), "É": ("E", 1), "Æ": ("A", 0), "Ø": ("O", 0)}


def _letters(s: str):
    for c in s.upper().translate(_PLAIN):
        c, dots = _DOTS.get(c, (c, 0))
        name = "STCFN%03d" % ord(c) if ord(c) < 128 else ""
        yield (W.picture(name)[0] if name and W.has(name) else None), dots


def text_w(s: str, times=1) -> int:
    return sum(4 if p is None else p.shape[1] for p, _ in _letters(s)) * times


def text(img, s: str, x, y, times=1, align=0.0):
    x = int(x - text_w(s, times) * align)
    for p, dots in _letters(s):
        if p is None:
            x += 4 * times
            continue
        _paste(img, p, x, y, times)
        if dots:
            col = p[p[..., 3] > 0][:, :3].max(0)
            mid = x + p.shape[1] * times // 2
            for dx in ((-2, 1) if dots == 2 else (-1,)):
                a, b = max(0, mid + dx * times), max(0, y - 2 * times)
                img[b:b + times, a:a + (times if dots == 2 else 2 * times)] = col
        x += p.shape[1] * times
    return x


def number(img, s: str, right, y, kind="STTNUM", times=1):
    """Digits set from the right, with the dot the game never needed."""
    wide = W.picture(kind + "0")[0].shape[1]
    x = right
    for c in reversed(s):
        if c.isdigit():
            x -= wide * times
            p = W.picture(kind + c)[0]
            _paste(img, p, x + (wide - p.shape[1]) * times // 2, y, times)
        elif c == ".":
            p = W.picture(kind + "0")[0]
            col, h, d = p[p[..., 3] > 0][:, :3].max(0), p.shape[0], 2 if wide > 8 else 1
            x -= (d + 2) * times
            img[y + (h - d - 1) * times:y + (h - 1) * times, x + times:x + (d + 1) * times] = col
        elif c == "%" and W.has("STTPRCNT"):
            p = W.picture("STTPRCNT")[0]
            _paste(img, p, x, y, times)            # stands to the right of the digits
        elif c == "-" and W.has("STTMINUS"):
            p = W.picture("STTMINUS")[0]
            x -= p.shape[1] * times
            _paste(img, p, x, y + 3 * times, times)
    return x


# --- the film in the game's colours --------------------------------------------------------
@lru_cache(maxsize=1)
def _closest() -> np.ndarray:
    """For 32 x 32 x 32 colours, which of its own the game would have used."""
    pal = W.palette(0).astype(np.float32)
    g = np.arange(32, dtype=np.float32) * 255 / 31
    cube = np.stack(np.meshgrid(g, g, g, indexing="ij"), -1).reshape(-1, 3)
    k = np.array([2.0, 4.0, 3.0], np.float32)
    return np.concatenate([np.argmin((((c[:, None] - pal[None]) ** 2) * k).sum(2), 1) for c in np.array_split(cube, 32)])


@lru_cache(maxsize=4)
def _nearest(n: int) -> np.ndarray:
    """The same in its palette n, which is how it flashes the whole screen."""
    return W.palette(n)[_closest()].reshape(32, 32, 32, 3)


def film(frame_bgr, w, h, n=0) -> np.ndarray:
    small = cv2.resize(frame_bgr, (w, h), interpolation=cv2.INTER_AREA)
    # a touch more contrast, as the eye misses it once the colours are few
    soft = cv2.GaussianBlur(small, (0, 0), 1.2)
    small = cv2.addWeighted(small, 1.45, soft, -0.45, 0)
    q = small >> 3
    return _nearest(n)[q[..., 2], q[..., 1], q[..., 0]].copy()


# --- what is known about the run ------------------------------------------------------------
class Run:
    def __init__(self, project, track, idx, tau):
        from .overlay import HudState
        self.pr, self.t, self.idx, self.tau = project, track, idx, tau
        self.st = st = HudState(track, tau)
        sh = self.sh = track.shooter
        self.n = len(st.rel)
        self.least = int(getattr(project, "min_shots", 0) or 0)
        hits = sh.alpha + sh.charlie + sh.delta + sh.mike
        full = 5 * max(1, hits)
        got = scoring.ipsc_points(sh) if hits and project.sport in ("IPSC", "USPSA", "SRA") else full
        self.share = max(0.0, min(1.0, got / full)) if hits else 1.0
        self.gone = len(st.fired) / self.n if self.n else 0.0
        self.health = int(round(100 * (1 - (1 - self.share) * self.gone)))
        if sh.dq and st.finished:
            self.health = 0
        # The quickest split so far, each time there is a new one worth mentioning.
        self.records, low = [], None
        for t, d in list(zip(st.rel, st.all_splits))[1:]:
            if low is not None and d < low:
                self.records.append((t, d))
            low = d if low is None else min(low, d)

    def name(self):
        """What they are called: just the one word, if that is all there is."""
        sh = self.sh
        return f"{sh.first_name} {sh.last_name}".strip() or sh.name()

    def face(self) -> str:
        st, tau = self.st, self.tau
        if self.sh.dq and st.finished:
            return "STFDEAD0"
        pain = min(4, max(0, (100 - self.health) // 20))
        if st.finished and (self.sh.stage_win or self.sh.stage_place == 1):
            return "STFGOD0"
        if any(0 <= tau - t < 1.2 for t, _ in self.records):
            return f"STFEVL{pain}"
        if st.finished and self.sh.mike + self.sh.no_shoot > 0 and tau - (st.final or 0) < 2:
            return f"STFOUCH{pain}"
        if len(st.fired) >= 3 and tau - st.fired[-1] < 0.5 and st.fired[-1] - st.fired[-3] < 0.75:
            return f"STFKILL{pain}"
        look = random.Random(int(max(0.0, tau + 100) * 2)).choice((0, 1, 1, 2))
        return f"STFST{pain}{look}"

    def message(self) -> Optional[str]:
        st, tau = self.st, self.tau
        if tau < 0:
            return "SHOOTER READY..." if tau > -1.5 else f"{self.name()} ENTERS THE STAGE."
        if st.finished:
            return "IF CLEAR, HAMMER DOWN, HOLSTER." if tau - st.final > 0.8 else "THAT WAS THE LAST ONE!"
        for t, d in reversed(self.records):
            if 0 <= tau - t < 1.6:
                return f"NEW FASTEST SPLIT: {d:.2f}!"
        if st.fired and tau - st.fired[-1] < 2.0:
            n = len(st.fired)
            return f"FIRST SHOT AT {st.fired[0]:.2f}." if n == 1 else f"SHOT {n}. SPLIT {st.split:.2f}."
        return "PICKED UP A BEEP!" if tau < 1.5 else None


# --- the parts of the screen ------------------------------------------------------------------
def status_bar(img, run: Run, x0: int, w: int, y: int):
    """The bar in the middle of w pixels, with stone on both sides where it does not reach."""
    side = W.flat("FLOOR7_2" if W.has("FLOOR7_2") else "GRNROCK") if W.has("FLOOR7_2") or W.has("GRNROCK") else None
    if side is None:
        img[y:y + BAR, x0:x0 + w] = (47, 47, 47)
    else:
        img[y:y + BAR, x0:x0 + w] = np.tile(side, (1, w // 64 + 1, 1))[:BAR, :w]
        img[y:y + 1, x0:x0 + w] = img[y:y + 1, x0:x0 + w] // 2
    x = x0 + (w - 320) // 2
    bar = img[y:y + BAR, max(0, x):x + 320]
    if x < 0:
        return
    at = lambda name, a, b: _put(bar, name, a, b)
    at("STBAR", 0, 0)
    if W.has("STARMS"):
        at("STARMS", 104, 0)
    sh, st = run.sh, run.st
    left = max(0, (run.n or run.least) - len(st.fired))
    number(bar, str(left), 44, 3)
    number(bar, f"{run.health}%", 90, 3)
    lit = int(np.ceil(run.gone * 6))
    for i in range(6):                              # the arms light up as the stage goes by
        at(("STYSNUM" if i < lit else "STGNUM") + str(i + 2), 111 + i % 3 * 12, 4 + i // 3 * 10)
    at(run.face(), 143, 0)
    hits = sh.alpha + sh.charlie + sh.delta + sh.mike
    armour = round(100 * sh.alpha / hits) if hits else 100
    number(bar, f"{armour}%", 221, 3)
    keys = (sh.mike == 0, sh.no_shoot + sh.procedurals == 0, bool(sh.stage_win or 0 < sh.stage_place <= 3))
    for i, k in enumerate(keys):
        if k and W.has(f"STKEYS{i}"):
            at(f"STKEYS{i}", 239, 3 + 10 * i)
    for i, v in enumerate((sh.alpha, sh.charlie, sh.delta, sh.mike)):
        number(bar, str(v), 288, 5 + 6 * i, "STYSNUM")
        number(bar, str(hits or run.least), 314, 5 + 6 * i, "STYSNUM")


def _weapon(img, run: Run, x0, w, floor):
    """The pistol, and what it does in the first moments after a shot."""
    age = run.tau - run.st.last if run.st.last is not None else 9.0
    step = age / TIC
    pic, flash = ("PISGA0", None) if step >= 13 else ("PISGB0", "PISFA0") if step < 6 else ("PISGC0", None)
    if not W.has(pic):
        return
    sway = 0.0 if step < 13 or run.tau < 0 else np.clip((age - 0.5) * 2, 0, 1)
    dx, dy = 8 * sway * np.cos(run.tau * 5.0), 6 * sway * abs(np.sin(run.tau * 5.0))
    up = 0 if run.tau >= 0 else int(np.clip(-run.tau * 90, 0, 70))      # raised on the beep
    x, y = x0 + (w - 320) // 2 + 1 + dx, floor - 168 + 32 + dy + up
    view = img[:floor]
    if flash and W.has(flash) and step < 5:
        _put(view, flash, x, y)
    _put(view, pic, x, y)


def _words(img, run: Run, x0, w, floor, second=False):
    """The line along the top, the clock, and where this is, just above the bar."""
    pr, sh = run.pr, run.sh
    if (m := run.message()):
        text(img, m, x0 + 3, 3)
    number(img, f"{max(0.0, run.st.clock):.2f}", x0 + w - 4, 3)
    rows = [f"{run.name()} - {sh.discipline}" if sh.discipline else run.name()]
    if pr.stage_name or pr.stage_no:
        from .overlay import _stage_title
        name = _stage_title(pr.stage_name, pr.stage_no)
        rows.insert(0, f"STAGE {pr.stage_no}: {name}" if pr.stage_no and name else name or f"STAGE {pr.stage_no}")
    if pr.match_name:
        rows.insert(0, pr.match_name)
    for i, r in enumerate(reversed(rows)):
        while r and text_w(r) > w * 0.62:
            r = r[:-1]
        text(img, r, x0 + 3, floor - 10 - 10 * i)
    if sh.stage_place:
        from .overlay import _ordinal
        text(img, _ordinal(sh.stage_place) + (f" OF {sh.stage_place_of}" if sh.stage_place_of else ""), x0 + w - 3, floor - 20, align=1)
        if sh.combined_place:
            text(img, f"{_ordinal(sh.combined_place)} COMBINED", x0 + w - 3, floor - 10, align=1)


def _trace(img, track, src_t, box, colour, dim=False):
    """Where they went, as a line on the game's own map."""
    if not track.trace or track.beep_time is None:
        return
    x0, y0, w, h = box
    pts = [p for p in track.trace if track.beep_time <= p[0] <= src_t]
    if len(pts) < 2:
        return
    view = img[y0:y0 + h, x0:x0 + w]
    xy = [(int(p[1] * w), int(p[2] * h)) for p in pts]
    for a, b, p, q in zip(pts, pts[1:], xy, xy[1:]):
        if b[0] - a[0] <= follow.BRIDGE:
            cv2.line(view, p, q, tuple(int(v) for v in np.array(colour) // (2 if dim else 1)), 1, cv2.LINE_8)
    times = np.array([p[0] for p in pts])
    for s in track.shots:
        t = s.t if hasattr(s, "t") else s
        if times[0] <= t <= src_t:
            x, y = xy[int(np.argmin(np.abs(times - t)))]
            view[max(0, y - 1):y + 2, max(0, x - 1):x + 2] = (255, 255, 115)
    x, y = xy[-1]
    cv2.circle(view, (x, y), 5, (255, 255, 255), 1, cv2.LINE_8)


def _enlarge(img, W_, H_) -> "np.ndarray":
    return cv2.resize(img, (W_, H_), interpolation=cv2.INTER_NEAREST)


def screen(project, tracks, tau, canvas_bgr, panels=None, ghost=None, src=None) -> np.ndarray:
    """The game's screen at a moment of the run, small. `panels` are boxes as shares of the picture."""
    H, Wd = canvas_bgr.shape[:2]
    two = project.mode == MODE_SBS and len(tracks) > 1
    h = LINES
    w = int(round(LINES * Wd / H / 2)) * 2
    if two and w < 640 or w < 320:                   # two bars have to fit next to each other
        k = (640 if two else 320) / w
        w, h = int(w * k), int(round(h * k / 2)) * 2
    runs = [Run(project, t, i, tau) for i, t in enumerate(tracks[:2 if two else 1])]
    gold = any(0 <= tau - t < 0.18 for r in runs for t, _ in r.records) or 0 <= tau < 0.15
    img = film(canvas_bgr, w, h, 10 if gold else 0)
    floor = h - BAR
    if project.mode != MODE_HUD:
        boxes = [(int(a * w), int(b * h), int(c * w), int(d * h)) for a, b, c, d in panels] if panels else [(0, 0, w, h)] * len(runs)
        for i, (r, box) in enumerate(zip(runs, boxes)):
            t = ghost if i == 1 and ghost is not None else r.t
            if r.t.beep_time is not None:
                _trace(img, t, (src(i) if src else r.t.beep_time + tau), box, (119, 255, 111) if i == 0 else (255, 75, 75))
    each = w // len(runs)
    for i, r in enumerate(runs):
        if project.mode == MODE_HUD:
            _weapon(img, r, i * each, each, floor)
        _words(img, r, i * each, each, floor)
        status_bar(img, r, i * each, each, floor)
    return img


# --- the end of the level ----------------------------------------------------------------------
def _tally(project, tracks, t, w, h) -> np.ndarray:
    """Finished: the numbers count up one after the other, as they always did."""
    img = np.zeros((h, w, 3), np.uint8)
    back = "WIMAP0" if W.has("WIMAP0") else "INTERPIC"
    if W.has(back):
        p = W.picture(back)[0][..., :3]
        img[:] = cv2.resize(p, (w, h), interpolation=cv2.INTER_NEAREST)
        img[:] = _nearest(0)[tuple((img // 2 >> 3)[..., k] for k in range(3))]
    each = w // len(tracks)
    for i, tr in enumerate(tracks):
        r = Run(project, tr, i, 1e6)
        x0, sh = i * each + (each - 320) // 2, r.sh
        mid = x0 + 160
        from .overlay import _stage_title
        name = _stage_title(project.stage_name, project.stage_no) or project.match_name or "STAGE"
        if text_w(name, 2) <= 312:
            text(img, name, mid, 6, 2, 0.5)
        else:
            text(img, name, mid, 10, 1, 0.5)
        if W.has("WIF"):
            _paste(img, W.picture("WIF")[0], mid - W.picture("WIF")[0].shape[1] // 2, 25)
        text(img, r.name() + (f" - {project.match_name}" if project.match_name else ""), mid, 43, 1, 0.5)
        for k, (label, v, at) in enumerate(_rows(project, r)):
            if t < at[0]:
                break
            y = 60 + 17 * k + (6 if k >= 4 else 0)
            text(img, label, x0 + 40, y, 2)
            part = min(1.0, (t - at[0]) / max(0.01, at[1] - at[0]))
            s = f"{v * part:.{4 if label == 'HIT FACTOR' else 2}f}" if isinstance(v, float) else str(int(round(v * part)))
            number(img, s, x0 + 282, y + 1, "WINUM" if W.has("WINUM0") else "STTNUM")
        end = _rows(project, r)[-1][2][1]
        if t > end + 0.4 and sh.stage_place:
            from .overlay import _ordinal
            line = _ordinal(sh.stage_place) + (f" OF {sh.stage_place_of}" if sh.stage_place_of else "")
            if sh.combined_place:
                line += f", {_ordinal(sh.combined_place)} COMBINED" + (f" OF {sh.combined_place_of}" if sh.combined_place_of else "")
            text(img, line, mid, h - 20, 1, 0.5)
        if t > end + 0.4:
            face = "STFGOD0" if sh.stage_win or sh.stage_place == 1 else "STFDEAD0" if sh.dq else f"STFEVL{min(4, (100 - r.health) // 20)}"
            _put(img, face, x0 + 4, h - 40)
    return img


def _rows(project, r: Run):
    sh = r.sh
    rows = [("ALPHA", sh.alpha), ("CHARLIE", sh.charlie), ("DELTA", sh.delta), ("MISS", sh.mike),
            ("TIME", float(r.t.result_time() or 0.0))]
    if scoring.is_hit_factor(project.sport):
        rows.append(("HIT FACTOR", float(r.t.hit_factor() or 0.0)))
    out, t = [], 1.3
    for label, v in rows:
        d = 0.45 if v else 0.1
        out.append((label, v, (t, t + d)))
        t += d + 0.15
    return out


def _melt(old, new, t) -> np.ndarray:
    """The old screen runs down off the new one, column by column."""
    h, w = new.shape[:2]
    rnd = random.Random(1993)
    y, out = -rnd.randrange(16), new.copy()
    for x in range(0, w, 2):
        if x:
            y = min(0, max(-15, y + rnd.randrange(3) - 1))
        n = t / TIC + y                              # tics since this column came loose
        fall = 0 if n <= 0 else int((2 ** min(n, 4) - 1) if n < 4 else 15 + (n - 4) * 8) * h // 200
        if fall < h:
            out[fall:, x:x + 2] = old[:h - fall, x:x + 2]
    return out


def ending(project, tracks, t, last_small) -> np.ndarray:
    h, w = last_small.shape[:2]
    img = _tally(project, tracks, t, w, h)
    return _melt(last_small, img, t) if t < 1.6 else img


# --- into the app ------------------------------------------------------------------------------
def compose(comp, tau, canvas, tracks, in_end, end_t, tau_draw):
    from .overlay import bgr_to_qimage
    pr = comp.pr
    H, Wd = canvas.shape[:2]
    panels = ghost = None
    if pr.mode == MODE_SBS and pr.layout != LAYOUT_GHOST and len(tracks) > 1:
        panels = [(r.left() / comp.W, r.top() / comp.H, r.width() / comp.W, r.height() / comp.H) for r in comp.panels]
    elif pr.mode == MODE_SBS and len(tracks) > 1:
        ghost = comp._ghost_track(tracks[1])
    n = 2 if pr.mode == MODE_SBS else 1
    img = screen(pr, tracks[:n], tau_draw, canvas, panels, ghost, lambda i: comp.src_time(i, tau_draw))
    if in_end:
        img = ending(pr, tracks[:n], end_t, img)
    return bgr_to_qimage(_enlarge(img, Wd, H)[..., ::-1].copy())


def edit_view(project, track, frame, src_t):
    from .overlay import bgr_to_qimage
    tau = src_t - track.beep_time if track.beep_time is not None else -1.0
    pr = project
    if pr.mode == MODE_SBS:                          # one video at a time while editing
        import copy
        pr = copy.copy(project)
        pr.mode = "topdown" if track.trace else MODE_HUD
    h, w = frame.shape[:2]
    return bgr_to_qimage(_enlarge(screen(pr, [track], tau, frame, src=lambda i: src_t), w, h)[..., ::-1].copy())


def film_sound(project, track, film, rate):
    """For listening while editing: the film's own sound with the tune and the effects on top."""
    from . import retro_sound
    if not on(project) or track.beep_time is None or film is None or not len(film):
        return None
    import copy
    pr = copy.copy(project)
    pr.mode, pr.tracks = MODE_HUD, [track]
    beep, end = track.beep_time, track.final_time() or 0.0
    key = (track.video_path, beep, tuple(track.shots), W.wads()[0].path)

    def what(seconds):
        a = max(0.0, beep - 2.0)
        tunes, fx = plan(pr, a - beep, end + 1.5, min(seconds - beep, end + 7.0))
        return [(x + a, y + a, n, v) for x, y, n, v in tunes], [(x + a, n, v) for x, n, v in fx if x < end + 1.5 - (a - beep)]
    return retro_sound.over(film, rate, key, what)


def plan(project, start, end_action, end_all):
    """What to play when, in seconds from `start`: (tunes, effects) for retro_sound.mix."""
    tunes = [(0.0, end_action - start, "D_E1M1" if W.has("D_E1M1") else "D_RUNNIN", 0.42),
             (end_action - start, end_all - start, "D_INTER" if W.has("D_INTER") else "D_DM2INT", 0.55)]
    fx = []
    n = 2 if project.mode == MODE_SBS else 1
    for i, t in enumerate(project.tracks[:n]):
        r, loud = Run(project, t, i, 1e6), 0.5 / n ** 0.5
        if i == 0:
            fx.append((-start, "DSGETPOW", 0.5))
        fx += [(s - start, "DSPISTOL", loud) for s in r.st.rel if start <= s < end_action]
        fx += [(s - start, "DSITEMUP", 0.5) for s, _ in r.records if start <= s < end_action]
        if i == 0:
            for _, v, (a, b) in _rows(project, r):
                at = end_action - start + a
                fx += [(at + k * 4 * TIC, "DSPISTOL", 0.35) for k in range(max(1, int((b - a) / (4 * TIC))))]
                fx.append((end_action - start + b, "DSBAREXP", 0.5))
    have = lambda name: W.has(name)
    return [p for p in tunes if have(p[2])], [q for q in fx if have(q[1])]
