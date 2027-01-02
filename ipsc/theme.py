"""Overlay theme: colours, shapes, fonts, the freely placed overlay elements, and the end screen.

A theme is plain data (saved inside the project, or as a .ipsctheme.json preset to reuse/share).
"""
from __future__ import annotations

import base64
import copy
import json
import uuid
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .i18n import N_, tr as _tr

SHAPES = {"clipped": _tr("Clipped corners"), "slanted": _tr("Slanted"), "rounded": _tr("Rounded"), "square": _tr("Square"),
          "pill": _tr("Pill")}
TARGETS = {"auto": _tr("Match the sport"), "ipsc": "IPSC", "ipsc_mini": _tr("IPSC Mini"), "uspsa": _tr("USPSA (metric)"),
           "idpa": "IDPA", "sra": _tr("SRA (IPSC outline)"), "steel": _tr("Steel (popper + plate)"),
           "custom": _tr("Custom image…"), "none": _tr("No target")}
ELEMENT_KINDS = {
    "name_plate": _tr("Name plate (name, division, club, logo)"),
    "clock": _tr("Run timer"),
    "shot_timeline": _tr("Shot timeline"),
    "splits_list": _tr("Splits list"),
    "stats_bar": _tr("Stats bar (3 metrics)"),
    "match_name": _tr("Match name"),
    "stage_name": _tr("Stage number and name"),
    "placement": _tr("Stage placing (from Shoot'n Score It)"),
    "metric": _tr("Single metric tile"),
    "text": _tr("Text"),
    "logo": _tr("Logo / image"),
    "design": _tr("Your own design (over the whole picture)"),
    "sponsors": _tr("Sponsor spots"),
    "shape": _tr("Shape / bar"),
    "gap": _tr("Gap between shooters (side-by-side)"),
    "hf_gauge": _tr("Hit factor gauge"),
    "cmp_shots": _tr("Shots by position"),
    "reload": _tr("Reload time"),
    "guns": _tr("Weapons (shots, splits and hits for each)"),
    "cmp_lead": _tr("Comparison: who leads"),
    "cmp_parts": _tr("Comparison: where the time goes"),
    "cmp_fields": _tr("Comparison: figures you choose"),
    "cmp_curve": _tr("Comparison: lead through the stage"),
}
# the pieces of the result card, for a result screen that is arranged by hand
END_KINDS = {
    "end_panel": _tr("Card background"), "end_title": _tr("Title"), "end_name": _tr("Name banner"),
    "end_info": _tr("Division and club"), "end_stat": _tr("Big number"), "end_target": _tr("Target with the hits"),
    "end_chips": _tr("Count of each hit"), "end_rows": _tr("Run breakdown"), "end_sponsors": _tr("Sponsors"),
    "end_footer": _tr("Stage win / difference"),
}
END_MODES = {"card": _tr("The result card"), "free": _tr("Arranged by me"), "image": _tr("Only my own picture"),
             "none": _tr("No result screen")}
WHEN = {"always": _tr("All the time"), "before": _tr("Before the beep"), "run": _tr("During the run"),
        "after": _tr("After the last shot")}
FITS = {"cover": _tr("Crop to fill"), "contain": _tr("Fit inside"), "stretch": _tr("Stretch")}
GAUGE_STYLES = {"speedometer": _tr("Speedometer"), "ring": _tr("Ring"), "bar": _tr("Bar"), "graph": _tr("Graph over the run"),
                "number": _tr("Number only")}
COMPARE_KINDS = ("cmp_lead", "cmp_parts", "cmp_fields", "cmp_curve")
PART_FIELDS = ["shots"]                       # under each position, as standard
CMP_FIELDS = ["cmp_first", "cmp_avg_split", "cmp_avg_transition", "cmp_standing", "cmp_running", "cmp_hf"]


def comparison_elements() -> List["Element"]:
    """Everything there is to compare with, laid out round two films side by side."""
    return [
        Element("cmp_lead", 0.5, 0.256, align="center"),
        Element("cmp_shots", 0.014, 0.125, params={"w": 0.97}),
        Element("cmp_parts", 0.007, 0.985, valign="bottom", scale=0.86, params={"w": 0.465, "fields": list(PART_FIELDS)}),
        Element("cmp_fields", 0.5, 0.985, align="center", valign="bottom", params={"w": 0.17, "slots": list(CMP_FIELDS)}),
        Element("cmp_curve", 0.993, 0.985, align="right", valign="bottom", params={"w": 0.395, "h": 0.20}),
    ]


GAUGE_SHOWS = {"average": _tr("Average so far"), "pace": _tr("Pace now")}

LAYOUT_VERSION = 3       # bump when default_elements gains something old files should get

DEFAULT_COLORS = {
    "shooter1": "#D6B25E", "shooter2": "#6F8FB8",
    "panel": "#E1121210",            # #AARRGGBB
    "card": "#F01E1E1B",
    "text": "#EEEBE2", "label": "#A39F94", "ink": "#12110E",
    "shot": "#C8453C", "fast": "#7FB069", "normal": "#E6E2D6", "slow": "#D19A3A", "transition": "#C8453C", "reload": "#B58AD0", "move": "#4FA3F0", "gun": "#2FD6C4",
    "draw": "#8C939C", "final": "#7FB069", "best": "#9C7BB5",
    "zone_a": "#6FA35A", "zone_c": "#D9B85C", "zone_d": "#C9824A",
}


def new_id() -> str:
    return uuid.uuid4().hex[:10]


@dataclass
class Element:
    kind: str
    x: float = 0.0                 # anchor position, fraction of the shooter's area (0..1)
    y: float = 0.0
    align: str = "left"            # x anchors the element's left / center / right edge
    valign: str = "top"            # y anchors the element's top / bottom edge
    scale: float = 1.0
    enabled: bool = True
    params: dict = field(default_factory=dict)
    id: str = field(default_factory=new_id)

    def title(self) -> str:
        base = ELEMENT_KINDS.get(self.kind) or END_KINDS.get(self.kind, self.kind)
        if self.kind == "metric":
            from .scoring import label
            return _tr("Metric: {0}", _tr(label(self.params.get('metric', ''))))
        if self.kind == "end_stat":
            from .scoring import label
            m = self.params.get("metric")
            return f"{base}: {_tr(label(m))}" if m else f"{base} {int(self.params.get('box', 0)) + 1}"
        if self.kind == "text":
            return _tr("Text: {0}", self.params.get('text', '')[:24])
        if self.kind == "shape":
            name = self.params.get("name", "bar")
            return _tr("Shape: {0}", _tr(name) if name in (N_("bar"), N_("header bar")) else name)
        return base


def make_element(d: dict) -> Element:
    """From a file, which may have been written by a newer version or by hand."""
    return Element(**{k: v for k, v in d.items() if k in Element.__dataclass_fields__})


@dataclass
class EndScreen:
    target: str = "auto"
    custom_target: str = ""        # asset id
    title: str = ""                # empty = stage name
    stats: List[str] = field(default_factory=list)   # empty = chosen by sport
    rows: List[str] = field(default_factory=list)    # empty = chosen by sport
    show_logo: bool = True
    show_sponsors: bool = True
    background: str = "grid"       # grid / blur / solid / image / video
    # card: the app's result card. free: its pieces, and whatever else, where you put them. image: only a picture of your
    # own. none: no result screen at all, the film ends with the run.
    mode: str = "card"
    image: str = ""                # asset id, for background "image" and for the mode of that name
    image_fit: str = "cover"       # cover / contain / stretch
    elements: List["Element"] = field(default_factory=list)      # for "free"


@dataclass
class Theme:
    name: str = "Default"
    colors: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COLORS))
    shape: str = "clipped"
    corner: float = 1.0
    brackets: bool = True
    hazard: bool = True
    border: bool = False
    font_family: str = ""          # "" = bundled Barlow Condensed
    italic: bool = True
    scale: float = 1.0
    # after_last: how visible the finished trace stays once the last shot has been fired, 0-100 %
    # after_last: how visible the finished trace stays once the last shot has been fired, 0-100 %
    # label_gap: how far the name tag sits from the shooter, as a % of their size on screen
    # label_when: always / start / course / start_course / start_stop
    trace: dict = field(default_factory=lambda: {"width": 1.0, "markers": True, "label": True,
                                                 "marker_style": "dots",          # or "numbers"
                                                 "beads": True, "after_last": 35,
                                                 "label_gap": 150, "label_when": "always"})
    canvas: str = ""               # "" = laid out on the wide picture; "9:16" = on the upright one
    elements: List[Element] = field(default_factory=list)
    # Which generation of the default layout this one was built from. A file saved before a
    # new element existed is brought up to date once, and stamped, so a later deliberate
    # deletion is not undone every time the file is opened.
    layout_version: int = LAYOUT_VERSION
    end: EndScreen = field(default_factory=EndScreen)

    def color(self, key: str) -> str:
        return self.colors.get(key, DEFAULT_COLORS.get(key, "#FFFFFF"))

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Theme":
        d = copy.deepcopy(d or {})
        els = [make_element(e) for e in d.pop("elements", [])]
        e = d.pop("end", None) or {}
        e["elements"] = [make_element(q) for q in e.get("elements") or []]
        end = EndScreen(**{k: v for k, v in e.items() if k in EndScreen.__dataclass_fields__})
        colors = dict(DEFAULT_COLORS)
        colors.update(d.pop("colors", {}))
        known = {k: v for k, v in d.items() if k in Theme.__dataclass_fields__}
        t = Theme(colors=colors, elements=els, end=end, **known)
        if not t.elements:
            t.elements = default_elements()
        else:
            _upgrade_layout(t, int(d.get("layout_version", 0)))
        t.layout_version = LAYOUT_VERSION
        return t

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)


def _upgrade_layout(t: "Theme", was: int) -> None:
    """Bring a saved layout up to the current one, once.

    Saved files keep their own element list, which is what lets people lay the overlay out
    as they like - but it also means a stage saved last week has no idea the match name or
    the placing box exist, and would never show them. Anything added since the file was
    written is appended now, and the file is stamped so that deleting one afterwards sticks.
    """
    if was >= LAYOUT_VERSION:
        return
    have = {e.kind for e in t.elements}
    if was < 2:
        # the match, the stage and the placing box, and the bar that made room for them
        for e in default_elements():
            if e.kind in ("match_name", "stage_name", "placement") and e.kind not in have:
                t.elements.append(e)
        for e in t.elements:
            if e.kind == "stats_bar" and "height" not in e.params:
                e.params = dict(e.params, height=104)
    if was < 3 and "hf_gauge" not in have:
        t.elements.append(gauge_element())


def gauge_element() -> Element:
    """There to be ticked, not on from the start."""
    return Element("hf_gauge", 0.986, 0.16, align="right", enabled=False, params={"style": "speedometer"})


def default_elements() -> List[Element]:
    return [
        Element("shape", 0.014, 0.017, params={"name": "header bar", "w": 0.972, "h": 0.072, "fill": "panel",
                                               "underline": "shooter", "stripes": True, "style": ""}),
        Element("name_plate", 0.023, 0.026, params={"background": False, "show_division": True, "show_club": True,
                                                     "logo": "shooter_logo", "club_logo": True}),
        Element("clock", 0.976, 0.026, align="right", params={"background": False, "label": "RUN TIME",
                                                               "decimals": 3, "status": True}),
        Element("shot_timeline", 0.014, 0.105, params={"w": 0.972, "caption": "SHOTS"}),
        Element("splits_list", 0.023, 0.16, params={"rows": 10}),
        Element("sponsors", 0.986, 0.16, align="right", params={"source": "shooter", "layout": "column",
                                                                 "height": 70, "title": N_("SPONSORS"), "cycle": 0}),
        Element("match_name", 0.023, 0.838, params={"background": True, "size": 24, "label": N_("MATCH")}),
        Element("stage_name", 0.023, 0.893, params={"background": True, "size": 24}),
        Element("placement", 0.977, 0.838, align="right",
                params={"background": True, "size": 46}),
        Element("stats_bar", 0.5, 0.983, align="center", valign="bottom",
                params={"slots": ["shots_of_total", "shot_time", "split"], "pulse": "shot_time",
                        "height": 104}),
        Element("gap", 0.5, 0.017, align="center"),
        gauge_element(),
    ]


def upright_elements() -> List[Element]:
    """A first layout for upright video: above and below the film, clear of what Instagram puts over the edges."""
    return [
        Element("match_name", 0.04, 0.140, scale=1.1, params={"background": True, "size": 24, "label": N_("MATCH"), "anchor": "free"}),
        Element("stage_name", 0.04, 0.185, scale=1.1, params={"background": True, "size": 24, "anchor": "free"}),
        Element("placement", 0.96, 0.140, align="right", scale=1.1, params={"background": True, "size": 46, "anchor": "free"}),
        Element("shape", 0.03, 0.245, params={"name": "header bar", "w": 0.94, "h": 0.043, "fill": "panel",
                                              "underline": "shooter", "stripes": True, "style": ""}),
        Element("name_plate", 0.045, 0.2495, params={"background": False, "show_division": True, "show_club": True,
                                                     "logo": "shooter_logo", "club_logo": True}),
        Element("clock", 0.955, 0.2495, align="right", params={"background": False, "label": "RUN TIME", "decimals": 3, "status": True}),
        Element("shot_timeline", 0.03, 0.297, params={"w": 0.94, "caption": "SHOTS"}),
        Element("stats_bar", 0.5, 0.735, align="center", valign="bottom", scale=1.05,
                params={"slots": ["shots_of_total", "shot_time", "split"], "pulse": "shot_time", "height": 104}),
        Element("splits_list", 0.04, 0.745, params={"rows": 5}),
        Element("sponsors", 0.96, 0.745, align="right", params={"source": "shooter", "layout": "column", "height": 70,
                                                                "title": N_("SPONSORS"), "cycle": 0}),
        Element("gap", 0.5, 0.20, align="center"),
        gauge_element(),
    ]


def default_theme() -> Theme:
    return Theme(elements=default_elements())


# ---------------------------------------------------------------------------
# image assets (logos, sponsors, custom targets) – stored inside the project so it stays portable
# ---------------------------------------------------------------------------
@dataclass
class Asset:
    name: str
    data: str                      # base64 PNG/JPG/SVG bytes
    id: str = field(default_factory=new_id)

    @staticmethod
    def from_file(path: str, name: Optional[str] = None) -> "Asset":
        import os
        with open(path, "rb") as fh:
            raw = fh.read()
        return Asset(name or os.path.splitext(os.path.basename(path))[0], base64.b64encode(raw).decode("ascii"))

    def bytes(self) -> bytes:
        return base64.b64decode(self.data)
