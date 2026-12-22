"""Undo/redo: correct, and small enough to keep in the file."""
import copy, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import history as H


def stage(shots=(1.0, 2.0), trace_n=400, name="Stage 4"):
    tr = [[round(0.01 * i, 4), 0.5, 0.5] for i in range(trace_n)]
    return {"stage_name": name, "sport": "IPSC", "min_shots": 0,
            "tracks": [{"video_path": "a.mp4", "shots": list(shots), "trace": tr,
                        "shooter": {"first": "Johan", "last": "Andersson", "alpha": 7}},
                       {"video_path": "b.mp4", "shots": [3.0], "trace": tr,
                        "shooter": {"first": "Erik", "last": "Lindqvist", "alpha": 9}}],
            "theme": {"accent": "#f0a"}}


# --- a patch is only what changed ----------------------------------------
a = stage()
b = copy.deepcopy(a)
b["tracks"][0]["shots"] = [1.0, 2.0, 2.5]
before, after = H.diff(a, b)
assert set(before) == {"tracks"} and set(before["tracks"]) == {"0"}, \
    f"only the edited track should appear, got {before}"
assert set(before["tracks"]["0"]) == {"shots"}, "and only the field that changed"
assert "trace" not in json.dumps(before), "the trace must not ride along"
step = len(json.dumps([before, after]))
whole = len(json.dumps(b))
assert step < whole / 20, f"a one-shot edit should be tiny next to the project ({step} vs {whole})"

# --- round trip -----------------------------------------------------------
assert H.apply_patch(a, after) == b, "forward patch rebuilds the new state"
assert H.apply_patch(b, before) == a, "and back again"

# --- undo and redo across different kinds of edit -------------------------
h = H.History()
s0 = stage()
s1 = copy.deepcopy(s0); s1["tracks"][0]["shots"] = [1.0, 2.0, 2.5]
s2 = copy.deepcopy(s1); s2["tracks"][1]["shooter"]["alpha"] = 11       # a score edit
s3 = copy.deepcopy(s2); s3["theme"]["accent"] = "#0af"                  # an overlay edit
s4 = copy.deepcopy(s3); s4["stage_name"] = "Stage 5"                    # a stage field
for old, new, label in ((s0, s1, "correct shot"), (s1, s2, "edit score"),
                        (s2, s3, "overlay"), (s3, s4, "rename")):
    assert h.push(old, new, label) is True
assert h.push(s4, s4, "nothing") is False, "an edit that changed nothing is not recorded"
assert len(h.steps) == 4 and h.cursor == 4

cur = copy.deepcopy(s4)
assert h.undo_label() == "rename"
cur = h.undo(cur); assert cur == s3, "undo a stage field"
cur = h.undo(cur); assert cur == s2, "undo an overlay change"
cur = h.undo(cur); assert cur == s1, "undo a score edit"
cur = h.undo(cur); assert cur == s0, "undo a shot correction"
assert not h.can_undo() and h.undo(cur) is None, "nothing before the start"
for want in (s1, s2, s3, s4):
    cur = h.redo(cur); assert cur == want
assert not h.can_redo() and h.redo(cur) is None

# a fresh edit after undoing throws away the redo branch
h.undo(cur); h.undo(s3)
n = h.cursor
assert h.push(s2, s3, "again") and h.cursor == n + 1 and len(h.steps) == n + 1

# --- tracks appearing and disappearing ------------------------------------
one = stage(); one["tracks"] = one["tracks"][:1]
two = stage()
h2 = H.History()
assert h2.push(one, two, "second shooter")
back = h2.undo(copy.deepcopy(two))
assert len(back["tracks"]) == 1 and back == one, "removing a track must undo cleanly"
assert h2.redo(back) == two

# --- only what happened since the last deliberate save is kept -------------
h3 = H.History()
st = stage()
for i in range(6):
    nxt = copy.deepcopy(st); nxt["tracks"][0]["shots"] = [1.0] * (i + 2)
    h3.push(st, nxt, f"edit {i}")
    st = nxt
h3.mark_saved()
assert h3.unsaved == 0 and h3.to_blob() == "", "right after a save there is nothing outstanding"
for i in range(2):
    nxt = copy.deepcopy(st); nxt["stage_name"] = f"after save {i}"
    h3.push(st, nxt, f"later {i}")
    st = nxt
assert h3.unsaved == 2
kept = H.History.from_blob(h3.to_blob())
assert len(kept.steps) == 2, f"only the two edits since the save are stored, got {len(kept.steps)}"
assert [s.label for s in kept.steps] == ["later 0", "later 1"]
cur2 = copy.deepcopy(st)
cur2 = kept.undo(cur2); cur2 = kept.undo(cur2)
assert cur2["stage_name"] == "Stage 4", "the restored history really undoes"

# --- the stored form is compressed and survives damage --------------------
blob = h3.to_blob()
assert len(blob) < 2000, f"the stored history should be small, got {len(blob)} chars"
assert H.History.from_blob("not a real blob").steps == [], "a damaged history must not block opening"
assert H.History.from_blob("").steps == []

# --- the cap holds --------------------------------------------------------
h4 = H.History()
st = stage()
for i in range(H.MAX_STEPS + 25):
    nxt = copy.deepcopy(st); nxt["min_shots"] = i + 1
    h4.push(st, nxt, str(i))
    st = nxt
assert len(h4.steps) == H.MAX_STEPS and h4.cursor == H.MAX_STEPS
assert st["min_shots"] == H.MAX_STEPS + 25, "sanity: the last push set this"
assert h4.undo(copy.deepcopy(st))["min_shots"] == H.MAX_STEPS + 24, "the newest steps survive the cap"
print("OK")
