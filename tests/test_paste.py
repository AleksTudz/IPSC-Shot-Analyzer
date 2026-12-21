"""Reading a stage's scores from text copied out of the browser."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import ssi_paste as P

# --- what the stage page puts on the clipboard, labels and all ------------
LABELLED = """
Targets & rounds
Medium course, Comstock
Rounds: 21
Max points: 105
Scores
Name
1. Eastcastle
HF
6.2702
TIME
15.47
PTS
97
A
17
C
4
D
0
M
0
PROC
0
NS
0
VRF
Y
Name
2. Robin Hallgren
HF
5.2386
TIME
19.28
PTS
101
A
19
C
2
D
0
M
0
PROC
0
NS
0
VRF
Y
Name
16. Viktor Nasstrom
HF
1.5331
TIME
31.31
PTS
48
A
12
C
6
D
0
M
3
PROC
0
NS
0
VRF
Y
"""
rows = P.parse_scores(LABELLED)
assert len(rows) == 3, f"expected 3 rows, got {len(rows)}"
r = rows[0]
assert (r.rank, r.name) == (1, "Eastcastle")
assert (r.a, r.c, r.d, r.miss, r.procedural, r.no_shoot) == (17, 4, 0, 0, 0, 0)
assert abs(r.hit_factor - 6.2702) < 1e-9 and abs(r.time - 15.47) < 1e-9 and r.points == 97
assert r.verified is True
assert rows[2].name == "Viktor Nasstrom" and rows[2].miss == 3 and rows[2].rank == 16
assert rows[1].hits == 21 and rows[2].scored == 21, "A+C+D(+M) should come to the stage's round count"

# the header rides along: the round count is the stage minimum
assert P.parse_rounds(LABELLED) == 21
assert P.parse_rounds("Max points: 105") == 21, "fall back to max points / 5"
assert P.parse_rounds("nothing useful here") is None

# --- a plain table copy, tab separated ------------------------------------
TABULAR = (
    "1. Eastcastle\t6.2702\t15.47\t97\t17\t4\t0\t0\t0\t0\tY\n"
    "2. Robin Hallgren\t5.2386\t19.28\t101\t19\t2\t0\t0\t0\t0\tY\n"
    "16. Viktor Nasstrom\t1.5331\t31.31\t48\t12\t6\t0\t3\t0\t0\tY\n")
t = P.parse_scores(TABULAR)
assert len(t) == 3, f"expected 3 tabular rows, got {len(t)}"
assert (t[0].name, t[0].a, t[0].c) == ("Eastcastle", 17, 4)
assert t[2].miss == 3 and t[2].rank == 16
# rank in its own cell, and columns separated by runs of spaces
assert P.parse_scores("3   Hector Vesterlund   6.8943   15.23   105   21   0   0   0   0   0")[0].a == 21

# --- it must not invent rows ---------------------------------------------
assert P.parse_scores("") == []
assert P.parse_scores("just some prose about a match, no scores at all") == []
assert P.parse_scores("Name\tHF\tTIME\tPTS\tA\tC\tD\tM\tPROC\tNS\tVRF") == [], "a header row is not a score"

# --- picking the shooter out of the list ----------------------------------
assert P.pick(rows, "Robin", "Hallgren").rank == 2
assert P.pick(rows, "robin", "hallgren").rank == 2, "matching ignores case"
assert P.pick(rows, "", "Nasstrom").rank == 16, "a surname alone is enough"
assert P.pick(rows, "Nobody", "Here") is None, "no match must not guess"
assert P.pick([], "Robin", "Hallgren") is None

# --- decimal comma, as some locales copy it -------------------------------
c = P.parse_scores("1. Someone\t5,2386\t19,28\t101\t19\t2\t0\t0\t0\t0\tY")
assert c and abs(c[0].time - 19.28) < 1e-9, "a decimal comma must parse"
print("OK")
