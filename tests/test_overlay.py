"""Render every overlay element, a custom theme, logos/sponsors and every target type to stills."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication([])
from ipsc import scoring  # noqa: E402
from ipsc.detect import detect_beep, detect_shots  # noqa: E402
from ipsc.media import FrameReader, load_audio  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer  # noqa: E402
from ipsc.theme import TARGETS, Asset, Element, default_theme  # noqa: E402
import make_test_video  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
out = d / "overlay"
out.mkdir(parents=True, exist_ok=True)
if not (d / "shooter1.mp4").exists():
    make_test_video.make(d / "shooter1.mp4")
    make_test_video.make(d / "shooter2.mp4", beep=1.4, shots=(2.10, 2.38, 2.60, 3.95, 4.20, 4.41, 5.70, 5.95, 7.30,
                                                               7.55), path_offset=0.8, seed=2)


def logo(path, text, bg, fg="#ffffff", w=240, h=120, round_=False):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(bg))
    p.setPen(Qt.NoPen)
    if round_:
        p.drawEllipse(QRectF(0, 0, h, h))
    else:
        p.drawRoundedRect(QRectF(0, 0, w, h), 18, 18)
    p.setPen(QColor(fg))
    f = QFont()
    f.setPixelSize(int(h * 0.36))
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(0, 0, h if round_ else w, h), Qt.AlignCenter, text)
    p.end()
    img.save(str(path))
    return str(path)


assets = {}
for name, txt, bg, rnd, w in (("club", "SPK", "#1d5fa8", True, 120), ("team", "TJ", "#222222", True, 120),
                              ("sp1", "AMMO+", "#c0392b", False, 260), ("sp2", "OPTIX", "#16a085", False, 220),
                              ("sp3", "HOLSTR", "#8e44ad", False, 240)):
    a = Asset.from_file(logo(out / f"{name}.png", txt, bg, round_=rnd, w=w), name)
    assets[name] = a


def track(path, sh):
    a = load_audio(str(path))
    b = detect_beep(a).time
    t = Track(video_path=str(path), shooter=sh, beep_time=b)
    t.set_shots(detect_shots(a, b))
    return t


s1 = Shooter("Johan", "Andersson", "", "Stockholms PK", "Production Optics", 0, 14, 4, 1, 1, 0,
             power_factor="Minor", classification="A", logo_id=assets["team"].id, club_logo_id=assets["club"].id,
             sponsor_ids=[assets["sp1"].id, assets["sp2"].id, assets["sp3"].id])
s1.score = scoring.ipsc_points(s1)
s2 = Shooter("Erik", "Lindqvist", "", "Göteborgs SK", "Standard", 0, 16, 3, 1, 0, 1, power_factor="Major",
             club_logo_id=assets["club"].id, sponsor_ids=[assets["sp2"].id])
s2.score = scoring.ipsc_points(s2)
t1, t2 = track(d / "shooter1.mp4", s1), track(d / "shooter2.mp4", s2)


def render(pr, name, taus=(2.6,), end=True):
    n = 2 if pr.mode == "sbs" else 1
    rds = [FrameReader(t.video_path) for t in pr.tracks[:n]]
    comp = Composer(pr, [r.info for r in rds])
    for tau in taus:
        frames = [r.frame_at(comp.src_time(i, tau)) for i, r in enumerate(rds)]
        comp.compose(tau, frames).save(str(out / f"{name}_{tau}.jpg"), quality=88)
    if end:
        frames = [r.frame_at(comp.src_time(i, 6)) for i, r in enumerate(rds)]
        comp.compose(6, frames, force_end=True).save(str(out / f"{name}_end.jpg"), quality=88)


all_assets = {a.id: a for a in assets.values()}

# 1) default theme, HUD, with logos + sponsors
pr = Project(mode="hud", stage_name="Stage 3", tracks=[t1], assets=all_assets)
render(pr, "default_hud", (2.6,))

# 2) a very different custom theme with extra elements
th = default_theme()
th.shape, th.italic, th.font_family, th.brackets, th.hazard, th.border = "rounded", False, "DejaVu Sans", False, False, True
th.colors.update({"shooter1": "#E53935", "shooter2": "#1E88E5", "panel": "#C0101418", "text": "#FFFFFF",
                  "label": "#B0BEC5", "ink": "#FFFFFF", "card": "#F0101418"})
th.elements.append(Element("metric", 0.986, 0.55, align="right", params={"metric": "hit_factor"}))
th.elements.append(Element("metric", 0.986, 0.70, align="right", params={"metric": "fastest_split_live"}))
th.elements.append(Element("text", 0.5, 0.80, align="center", params={"text": "{name} · {division} · {club}",
                                                                      "size": 26, "background": True}))
th.elements.append(Element("logo", 0.014, 0.83, valign="bottom", params={"source": "club_logo", "height": 110}))
for e in th.elements:
    if e.kind == "stats_bar":
        e.params["slots"] = ["shots", "shot_time", "split", "shots_per_sec"]
    if e.kind == "sponsors":
        e.params.update(layout="row", height=56)
        e.x, e.y = 0.986, 0.98 - 0.16
        e.valign = "bottom"
th.end.target = "ipsc_mini"
th.end.background = "solid"
pr = Project(mode="topdown", stage_name="Club match – Stage 5", tracks=[t1], assets=all_assets, theme=th)
render(pr, "custom_topdown", (2.6, 4.3))

# 3) side-by-side panels, IPSC
pr = Project(mode="sbs", stage_name="Stage 1", tracks=[t1, t2], assets=all_assets)
render(pr, "sbs", (4.0,))

# 4) every target type on the end screen (single shooter); IDPA sport for the IDPA one
for kind in TARGETS:
    if kind == "custom":
        continue
    th = default_theme()
    th.end.target = kind
    sport = "IDPA" if kind == "idpa" else ("USPSA" if kind == "uspsa" else "IPSC")
    sh = Shooter(**{**s1.__dict__})
    if sport == "IDPA":
        sh.idpa_down0, sh.idpa_down1, sh.idpa_down3, sh.idpa_miss, sh.idpa_pe, sh.idpa_hnt = 14, 4, 1, 1, 1, 0
        sh.discipline = "CO"
    tt = Track(**{**t1.__dict__, "shooter": sh})
    pr = Project(mode="hud", sport=sport, stage_name=f"{kind} target", tracks=[tt], assets=all_assets, theme=th)
    render(pr, f"target_{kind}", (), end=True)

# 5) custom target image
th = default_theme()
th.end.target = "custom"
img = QImage(300, 420, QImage.Format_ARGB32)
img.fill(QColor("#d8c7a0"))
qp = QPainter(img)
qp.setPen(QColor("#333"))
qp.drawRect(40, 60, 220, 300)
qp.drawText(QRectF(0, 0, 300, 420), Qt.AlignCenter, "MY TARGET")
qp.end()
img.save(str(out / "custom_target.png"))
ct = Asset.from_file(str(out / "custom_target.png"), "custom")
th.end.custom_target = ct.id
pr = Project(mode="hud", sport="SRA", stage_name="SRA stage", tracks=[t1], assets={**all_assets, ct.id: ct}, theme=th)
render(pr, "target_custom", (), end=True)

# 6) theme survives save/load
q = Project.from_json(pr.to_json())
assert q.theme.end.custom_target == ct.id and ct.id in q.assets and len(q.theme.elements) == len(th.elements)
print("rendered", len(list(out.glob("*.jpg"))), "stills to", out)
print("OK")
