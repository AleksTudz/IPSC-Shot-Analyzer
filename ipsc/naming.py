"""What an exported video is called: shooter-match-stage3-1080p.mp4."""
from __future__ import annotations

import re


def clean(text: str, most: int = 60) -> str:
    """Fit for a file name on Windows, macOS and Linux. Letters like å, ä and ö are fine on all three."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or "")
    text = re.sub(r"\.\s+", ".", text)                    # "A. Andersson" -> "A.Andersson"
    return re.sub(r"[\s_]+", "_", text.strip())[:most].strip("_.- ")


def video_name(project, shooters: int, height: int = 0) -> str:
    """Parts that are not filled in are left out. Without a number, the stage goes by its name."""
    who = "_vs_".join(clean(t.shooter.name(), 40) for t in project.tracks[:shooters])
    number = clean(re.sub(r"^\s*stage\b", "", project.stage_no or "", flags=re.I), 12)
    stage = f"stage{number}" if number else clean(project.stage_name)
    parts = [who, clean(project.match_name), stage, f"{height}p" if height else ""]
    return "-".join(q for q in parts if q) + ".mp4"
