"""Transitions between the parts of a match, and the cards that introduce a stage.  python tests/test_transitions.py"""
import json
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
import numpy as np
from PySide6.QtGui import QGuiApplication

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import audio_track, match_export as ME, transitions as T
from ipsc.match import Match
from ipsc.match_preview import Preview, Timeline
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track

here = os.path.dirname(os.path.abspath(__file__))
root = tempfile.mkdtemp(prefix="ipsc-tr-")

# every kind goes from one picture to the other, and is something in between on the way
a, b = T.solid(320, 180, "#C02020"), T.solid(320, 180, "#2040C0")
for kind in T.KIND_KEYS[1:]:
    for way in ("left", "right", "up", "down") if "direction" in T.USES[kind] else ("left",):
        j = T.Join(kind=kind, direction=way, color="#FFFFFF")
        assert np.array_equal(T.mix(a, b, j, 0.0), a) and np.array_equal(T.mix(a, b, j, 1.0), b), kind
        mid, near, far = T.mix(a, b, j, 0.5), T.mix(a, b, j, 0.02), T.mix(a, b, j, 0.985)
        assert mid.shape == a.shape and mid.dtype == np.uint8 and not np.array_equal(mid, a) and not np.array_equal(mid, b), kind
        assert np.abs(near.astype(int) - a).mean() < 12 and np.abs(far.astype(int) - b).mean() < 12, (kind, way, "jumps")
for size in (0.1, 2.5):
    for alpha in (0.0, 1.0):
        for kind in T.KIND_KEYS[1:]:
            T.mix(a, b, T.Join(kind=kind, size=size, alpha=alpha, ease="punch"), 0.93)
assert np.array_equal(T.mix(a, b, T.Join(), 0.9), b) and np.array_equal(T.mix(a, b, T.Join(), 0.1), a)
mid = T.mix(a, b, T.Join(kind="slide", direction="left"), 0.5)
assert tuple(mid[90, 5]) == tuple(a[0, 0]) and tuple(mid[90, 315]) == tuple(b[0, 0]), "leftwards: the new one comes from the right"
assert T.from_dict({"kind": "made up", "ms": "300", "x": 1}) == T.Join(ms=300)
print("kinds:", ", ".join(T.KIND_KEYS[1:]))


def film(name, colour, seconds=2.0):
    p = os.path.join(root, name)
    subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:size=640x360:rate=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-pix_fmt", "yuv420p", p], check=True)
    return p


t = Track(video_path=os.path.join(here, "testdata", "shooter1.mp4"), shooter=Shooter("Johan", "Andersson"))
t.beep_time = 1.0
t.set_shots([1.4, 1.8, 2.2])
pr = Project(stage_name="The Long One", stage_no="4", min_shots=12, tracks=[t])
pr.export.preroll, pr.export.end_hold, pr.export.end_in_ms, pr.export.end_out_ms = 0.3, 0.4, 100, 0
stage = os.path.join(root, "s.ipsc.json")
with open(stage, "w", encoding="utf-8") as f:
    f.write(pr.to_json())

m = Match(name="Test", base_dir=root)
m.add_clip(film("red.mp4", "red"))
m.add_stage(stage)
m.add_clip(film("blue.mp4", "blue"))
m.export.max_height, m.export.crf = 360, 23
plain = Timeline(m)
assert all(s.join is None for s in plain.slots) and plain.mixing(1, 0.0) is None, "nothing unless it is asked for"
assert not json.loads(m.to_json())["entries"][0]["card"]["enabled"]

m.entries[1].join = T.Join(kind="fade", ms=800)
m.entries[2].join = T.Join(kind="slide", ms=600, sound=False)
m.closing = T.Join(kind="dip", ms=500)
tl = Timeline(m)
assert abs(tl.total - plain.total) < 1e-9 and [s.start for s in tl.slots] == [s.start for s in plain.slots], "nothing moves"
j, k, side = tl.mixing(0, 1.9)
assert j.kind == "fade" and side == 1 and 0.3 < k < 0.5
j, k, side = tl.mixing(1, 0.1)
assert side == -1 and 0.5 < k < 0.75
assert tl.mixing(2, tl.slots[2].length - 0.01)[2] == 1

m.entries[1].card.enabled = True
m.entries[1].card.seconds = 1.0
with_card = Timeline(m)
assert [s.kind for s in with_card.slots] == ["clip", "card", "stage", "clip"] and abs(with_card.total - plain.total - 1.0) < 1e-9
pv = Preview(m, 180)
c = pv.card(m.entries[1])
assert (c.title, c.subtitle) == ("STAGE 4", "The Long One"), (c.title, c.subtitle)
assert m.entries[1].card.title == "{stage}", "the card itself keeps what it stands for"
assert pv.behind(m.entries[1]) is not None and pv.frame(with_card, 2.5).shape == (180, 320, 3)
red = pv.frame(with_card, 1.0)
half = pv.frame(with_card, 1.95)
assert red[90, 160, 2] > 200 and half[90, 160, 2] < 200, "the red is on its way out"

back = Match.from_json(m.to_json(), root)
assert back.state() == m.state(), "saved and opened again"
old = json.loads(m.to_json())
for e in old["entries"]:
    for key in ("join", "card", "card_join", "result"):
        del e[key]
del old["closing"]
was = Match.from_json(json.dumps(old), root)
assert not any(e.join.on() or e.card.enabled for e in was.entries) and was.entries[1].card.title == "{stage}"
print("timeline, cards and files: OK")

mix = audio_track.build(m, with_card)
at = lambda s: np.abs(mix[int(s * audio_track.RATE) - 400:int(s * audio_track.RATE) + 400].astype(int)).mean()
assert at(1.0) > 500 and at(1.99) < 0.25 * at(1.0), "the sound goes down with it"

out = os.path.join(root, "film.mp4")
ME.export_match(m, out)
cap = cv2.VideoCapture(out)
n, fps = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), cap.get(cv2.CAP_PROP_FPS)
assert abs(n / fps - with_card.total) < 0.2, (n / fps, with_card.total)
pics = []
while True:
    ok, f = cap.read()
    if not ok:
        break
    pics.append(f)
big = Preview(m, 360)
worst = 0.0
for s in (1.0, 1.85, 2.1, 2.5, 2.95, with_card.slots[3].start - 0.1, with_card.slots[3].start + 0.2, with_card.total - 0.6):
    want, got = big.frame(with_card, s), pics[min(len(pics) - 1, int(round(s * fps)))]
    d = np.abs(cv2.resize(want, (160, 90), interpolation=cv2.INTER_AREA).astype(int)
               - cv2.resize(got, (160, 90), interpolation=cv2.INTER_AREA)).mean()
    worst = max(worst, d)
    assert d < 14, f"the film differs from the preview at {s:.2f} s: {d:.1f}"
assert pics[-1].mean() < 25, "it ends in black"
print(f"the film is as long as the timeline and looks like the preview (off by {worst:.1f} at most)")

m.entries[1].result = "none"
m.export.aspect = "9:16"
short = Timeline(m)
assert abs(with_card.total - short.total - 0.5) < 0.02, "without the result screen"
ME.export_match(m, out)
assert ME.shape_of(out)[:2] == (1080, 1920)
print("upright, and without the result screen: OK")
print("OK")
