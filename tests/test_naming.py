"""Exported videos are called shooter-match-stage3-1080p.mp4."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc.models import Project, Track
from ipsc.naming import video_name


def named(who, match="", no="", stage=""):
    pr = Project(match_name=match, stage_no=no, stage_name=stage)
    pr.tracks = [Track() for _ in who]
    for t, w in zip(pr.tracks, who):
        t.shooter.display_name = w
    return video_name(pr, len(who), 1080)


for got, want in (
        (named(["A. Andersson"], "Arctic Open", "3", "Speed Trap"), "A.Andersson-Arctic_Open-stage3-1080p.mp4"),
        (named(["A. Andersson"], "Arctic Open", "Stage 12"), "A.Andersson-Arctic_Open-stage12-1080p.mp4"),
        (named(["A. Andersson"], "Arctic Open", "", "Speed Trap"), "A.Andersson-Arctic_Open-Speed_Trap-1080p.mp4"),
        (named(["A. Andersson"]), "A.Andersson-1080p.mp4"),
        (named(["Å. Öberg", "B. Ek"], "SM 2026: Växjö / Kronoberg", "3A"),
         "Å.Öberg_vs_B.Ek-SM_2026_Växjö_Kronoberg-stage3A-1080p.mp4")):
    print(got)
    assert got == want, want
assert len(named(["x" * 200, "y" * 200], "z" * 300, "", "w" * 300)) < 230
print("named")
