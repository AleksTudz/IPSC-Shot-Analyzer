"""A match: stages referenced rather than absorbed, clips with your own labels, links that survive."""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import history as hist
from ipsc.match import KIND_CLIP, KIND_STAGE, Entry, Match
from ipsc.models import Project, Shooter, Track

root = tempfile.mkdtemp(prefix="ipsc-match-")


def write_stage(name, stage_name, who="Johan"):
    t = Track(video_path=os.path.join(root, "v.mp4"), shooter=Shooter(who, "Andersson"))
    t.beep_time = 25.0
    t.set_shots([26.0, 26.4])
    p = os.path.join(root, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(Project(stage_name=stage_name, tracks=[t]).to_json())
    return p


s1 = write_stage("stage1.ipsc.json", "Stage 1 – The Gate")
s2 = write_stage("stage2.ipsc.json", "Stage 2 – Gropen", who="Erik")
s3 = write_stage("stage3.ipsc.json", "")                 # no stage name: fall back to the shooter
clip = os.path.join(root, "bloopers.mp4")
open(clip, "wb").write(b"not really a video")

# --- building one ---------------------------------------------------------
m = Match(name="Jingle All The Steel", club="Stockholms PK", base_dir=root)
m.add_stage(s1)
m.add_stage(s2)
e = m.add_clip(clip, label="Bloopers")
assert [x.title for x in m.entries[:2]] == ["Stage 1 – The Gate", "Stage 2 – Gropen"], \
    "a stage should name itself in the list without opening its video"
assert m.add_stage(s3).title == "Johan Andersson", "with no stage name, fall back to the shooter"
m.remove(3)
assert e.kind == KIND_CLIP and e.label == "Bloopers"
assert "Bloopers" in e.display(root), "a clip shows the label you wrote"

# --- order ----------------------------------------------------------------
m.move(2, 0)                                   # bloopers to the front
assert [x.label or x.title for x in m.entries][0] == "Bloopers"
m.move(0, 2)                                   # and back to the end
assert [x.title for x in m.entries[:2]] == ["Stage 1 – The Gate", "Stage 2 – Gropen"]
m.move(99, 0)                                  # no such entry: nothing happens
assert [x.title for x in m.entries[:2]] == ["Stage 1 – The Gate", "Stage 2 – Gropen"]
m.move(0, 99)                                  # dragged past the end lands at the end
assert (m.entries[-1].title == "Stage 1 – The Gate") and len(m.entries) == 3
m.move(2, 0)                                   # put it back
assert [x.label or x.title for x in m.entries] == ["Stage 1 – The Gate", "Stage 2 – Gropen", "Bloopers"]

# --- choosing what goes in this export ------------------------------------
assert len(m.ordered()) == 3
m.entries[1].include = False
assert [x.label or x.title for x in m.ordered()] == ["Stage 1 – The Gate", "Bloopers"], \
    "excluding an entry leaves the rest in order"
m.entries[1].include = True

# --- paths are stored relative, so the folder can move --------------------
assert not os.path.isabs(m.entries[0].path), "a stage beside the match is referenced relatively"
p = os.path.join(root, "match" + ".ipscmatch.json")
m.save(p)
assert "stage1.ipsc.json" in open(p, encoding="utf-8").read()
back = Match.load(p)
assert back.name == "Jingle All The Steel" and back.club == "Stockholms PK"
assert len(back.entries) == 3 and back.entries[2].label == "Bloopers"
assert back.entries[0].exists(back.base_dir), "the link must resolve after loading"

moved = os.path.join(tempfile.mkdtemp(prefix="ipsc-moved-"), "copy")
shutil.copytree(root, moved)
rel = Match.load(os.path.join(moved, "match.ipscmatch.json"))
assert rel.entries[0].exists(rel.base_dir), "moving the whole folder must keep the links"

# --- a stage that goes missing says so --------------------------------------
gone = Match.load(p)
os.remove(s2)
miss = gone.missing()
assert len(miss) == 1 and miss[0].title == "Stage 2 – Gropen", "a missing stage is reported, not dropped"
assert "[missing]" in miss[0].display(gone.base_dir)
assert len(gone.entries) == 3, "and it stays in the list so it can be relinked"
again = write_stage("stage2-again.ipsc.json", "Stage 2 – Gropen")
gone.relink(miss[0], again)
assert gone.missing() == [] and miss[0].exists(gone.base_dir)

# --- the intro, the music bed and the export settings round trip ----------
m2 = Match.load(p)
m2.intro.enabled = True
m2.intro.title = "Jingle All The Steel 2026"
m2.intro.subtitle = "Stockholms PK"
m2.intro.seconds = 5.0
m2.audio.path = os.path.join(root, "bed.mp3")
m2.audio.gain = 0.4
m2.export.preset = "instagram"
m2.save(p)
m3 = Match.load(p)
assert m3.intro.enabled and m3.intro.title == "Jingle All The Steel 2026" and m3.intro.seconds == 5.0
assert m3.audio.gain == 0.4 and m3.audio.duck is True
assert m3.export.preset == "instagram", "a match carries its own output settings"

# --- undo works on a match, with no changes to history.py ------------------
h = hist.History()
a = m3.state()
m3.entries[0].include = False
b = m3.state()
assert h.push(a, b, "exclude stage 1")
assert h.undo(b)["entries"][0]["include"] is True, "the match undoes like a stage does"
assert "base_dir" not in a and "history" not in a, "neither belongs in the state undo tracks"

# --- an unreadable stage file must not break the list ---------------------
bad = os.path.join(root, "bad.ipsc.json")
open(bad, "w").write("{ not json")
m4 = Match(base_dir=root)
assert m4.add_stage(bad).title == "bad.ipsc", "fall back to the file name rather than raising"
print("OK")

# --- trimming a clip and setting levels -----------------------------------
m5 = Match(base_dir=root)
c = m5.add_clip(clip, label="Bloopers")
assert c.span() == (0.0, None), "untrimmed runs the whole clip"
c.trim_in, c.trim_out = 2.0, 7.5
assert c.span() == (2.0, 5.5), "start and length, the way ffmpeg wants them"
c.trim_out = 0.0
assert c.span() == (2.0, None), "no end set means run to the end"
c.trim_in, c.trim_out = 5.0, 3.0            # end before start: ignore the end rather than go negative
assert c.span() == (5.0, None)
c.trim_in, c.trim_out, c.gain = 1.0, 4.0, 0.3
st = m5.add_stage(s1)
st.gain = 1.6                                # a stage can be lifted too
p5 = os.path.join(root, "levels.ipscmatch.json")
m5.save(p5)
m6 = Match.load(p5)
assert (m6.entries[0].trim_in, m6.entries[0].trim_out) == (1.0, 4.0), "trim survives saving"
assert m6.entries[0].gain == 0.3 and m6.entries[1].gain == 1.6, "so do the levels"
assert Entry().gain == 1.0 and Entry().trim_in == 0.0, "defaults leave a clip as recorded"
# an older match file without these fields still loads
old = json.loads(open(p5, encoding="utf-8").read())
for e in old["entries"]:
    e.pop("gain", None); e.pop("trim_in", None); e.pop("trim_out", None)
m7 = Match.from_json(json.dumps(old), root)
assert m7.entries[0].gain == 1.0 and m7.entries[0].span() == (0.0, None), \
    "a match saved before these existed must open unchanged"
print("OK (trim and levels)")

# --- the list says which stage is which -------------------------------------------------------
# Stages are added in the order they were shot, which is rarely the order they are listed in,
# and a name on its own does not say which stage it was.
import json as _json  # noqa: E402
import tempfile as _tf  # noqa: E402

with _tf.TemporaryDirectory() as _d:
    _p3 = os.path.join(_d, "s3.ipsc")
    _json.dump({"stage_name": "Santas naughty list", "stage_no": "3", "tracks": []}, open(_p3, "w"))
    _pn = os.path.join(_d, "sn.ipsc")
    _json.dump({"stage_name": "Unnumbered", "tracks": []}, open(_pn, "w"))
    _m = Match()
    _m.base_dir = _d
    assert _m.add_stage(_p3).display(_d) == "3. Santas naughty list"
    assert _m.add_stage(_pn).display(_d) == "Unnumbered"          # no number to show
    assert _m.add_stage(_p3, title="3. Santas naughty list").display(_d) == "3. Santas naughty list"

    _mp = os.path.join(_d, "m.match")
    open(_mp, "w").write(_m.to_json())
    assert Match.load(_mp).entries[0].display(_d) == "3. Santas naughty list"

    # A match saved before entries carried a number picks it up from the stage file on load.
    _raw = _json.loads(_m.to_json())
    for _e in _raw["entries"]:
        _e.pop("number", None)
    open(_mp, "w").write(_json.dumps(_raw))
    assert Match.load(_mp).entries[0].display(_d) == "3. Santas naughty list"
print("match list: each stage shows its number, and older matches pick theirs up on load")
