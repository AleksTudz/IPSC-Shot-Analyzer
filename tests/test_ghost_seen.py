"""Ghost mode: shooter 2 is seen as standard, dark clothes and all, and named above like shooter 1;
and the gap box never covers the clock or a name."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import cv2
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

from ipsc import match, overlay
from ipsc.media import VideoInfo
from ipsc.models import ExportSettings, Project, Track, export_settings
from ipsc.settings import AppSettings

app = QGuiApplication.instance() or QGuiApplication([])
rng = np.random.default_rng(2)

# --- dark clothes on gravel, the range officer in red right behind
bay = cv2.GaussianBlur(rng.integers(70, 150, (540, 960, 3), np.uint8), (0, 0), 2)
him = np.zeros(bay.shape[:2], np.uint8)
cv2.ellipse(him, (480, 270), (22, 48), 20, 0, 360, 1, -1)
film = bay.copy()
film[him > 0] = (34, 30, 30)
cv2.circle(film, (480, 345), 22, (40, 40, 200), -1)
std = ExportSettings().ghost_opacity
out = overlay.ghost_blend(bay, film, QColor(110, 140, 185), std, (480, 270, 110), bay)
moved = np.abs(out.astype(int) - bay).max(2)
seen = float((moved[him > 0] > 25).mean())
ro = float((out[330:360, 465:495, 2].astype(int) - out[330:360, 465:495, 1] > 60).mean())
print(f"{seen:.0%} of the dark shooter shows at the standard {std:.0%}; range officer {ro:.0%}")
assert seen > 0.9 and ro < 0.05

# --- an old standard of 30 % is lifted once; a choice stays
assert export_settings({"ghost_opacity": 0.30}).ghost_opacity == std
assert export_settings({"ghost_opacity": 0.45}).ghost_opacity == 0.45
assert export_settings({"ghost_opacity": 0.30, "ghost_v": 2}).ghost_opacity == 0.30
for made in (Project(), match.Match()):
    made.export.ghost_opacity = 0.30
    d = json.loads(made.to_json())
    load = (lambda q: match.Match.from_json(q, "")) if isinstance(made, match.Match) else Project.from_json
    assert load(json.dumps(d)).export.ghost_opacity == 0.30, "a choice was changed"
    d["export"].pop("ghost_v")
    assert load(json.dumps(d)).export.ghost_opacity == std
with tempfile.TemporaryDirectory() as tmp:
    f = os.path.join(tmp, "s.json")
    json.dump({"ghost_opacity": 0.3}, open(f, "w"))
    s = AppSettings.load(f)
    assert s.ghost_opacity == std
    s.ghost_opacity = 0.3
    s.save(f)
    assert AppSettings.load(f).ghost_opacity == 0.3

# --- both tags above, never on each other, and no jump as they pass
pr = Project()
sty = overlay.Style(pr.theme)
img = QImage(1920, 1080, QImage.Format_ARGB32)
p = QPainter(img)
last, worst = None, 0.0
for x in np.linspace(0.3, 0.7, 401):
    tag = None
    for i, at in enumerate((0.5, float(x))):
        t = Track(beep_time=0.0, trace=[(0.0, at, 0.6), (5.0, at, 0.6)], trace_size=0.1)
        t.shooter.display_name = f"Skytt {i + 1}"
        r = overlay.draw_trace(p, sty, QRectF(0, 0, 1920, 1080), t, 2.0, QColor(110, 140, 185), above=tag)
        assert r.bottom() < 0.6 * 1080, "a tag below the shooter"
        assert tag is None or not r.intersects(tag), f"tags on each other at {x:.3f}"
        tag = r
    worst = max(worst, abs(tag.y() - last) if last is not None else 0.0)
    last = tag.y()
for dx in (0.0, 0.01, 0.04, 0.08):                      # and wherever one is over, under or beside the other
    for y in np.linspace(0.45, 0.75, 151):
        tag = None
        for i, (ax, ay) in enumerate(((0.5, 0.6), (0.5 + dx, float(y)))):
            t = Track(beep_time=0.0, trace=[(0.0, ax, ay), (5.0, ax, ay)], trace_size=0.1)
            t.shooter.display_name = f"Skytt {i + 1}"
            r = overlay.draw_trace(p, sty, QRectF(0, 0, 1920, 1080), t, 2.0, QColor(110, 140, 185), above=tag)
            assert tag is None or not r.intersects(tag), f"tags on each other at {dx}, {y:.3f}"
            tag = r
p.end()
print(f"two tags pass each other: at most {worst:.1f} px a step")
assert worst < 6

# --- the gap box covers nothing, short names or long, two panels or one picture
frame = np.full((1080, 1920, 3), 90, np.uint8)
kept = {}
room = overlay._make_room


def after(rc, live, rects, scales, base):
    res = room(rc, live, rects, scales, base)
    if rc.gap is not None:
        for el in res:
            if not rects[el.id].isEmpty():
                assert not rects[el.id].intersects(rc.gap.adjusted(1, 0, -1, 0)), f"{el.kind} under the gap box"
        kept[rc.gap.left()] = kept.get(rc.gap.left(), 0) + 1
    return res


overlay._make_room = after
for layout in ("ghost", "panels"):
    for names in (("A. Bo", "C. Du"), ("Aleksander Tudzarovski", "Maximiliane Andersson-Lindqvist")):
        pr = Project(mode="sbs", layout=layout)
        pr.tracks = [Track(beep_time=1.0, shots=[2.0, 3.0, 4.0]) for _ in range(2)]
        for t, nm in zip(pr.tracks, names):
            t.shooter.display_name = nm
        info = [VideoInfo(path="", width=1920, height=1080, fps=30.0, frames=300) for _ in range(2)]
        overlay.Composer(pr, info).compose(2.5, [frame, frame])
assert kept, "no gap box was drawn"
print("the gap box covers nothing")
print("the ghost is seen")
