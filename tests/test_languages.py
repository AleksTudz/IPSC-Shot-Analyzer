"""Every text is there in every language, nothing in it is lost, and the windows open in all of them."""
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from ipsc import i18n  # noqa: E402

OTHERS = [c for c in i18n.LANGUAGES if c != "en"]
PLURAL = re.compile(r"\{(\d+)\|([^|{}]*)\|([^{}]*)\}")


def texts():
    """Everything the code asks to have translated."""
    out = {}
    for f in [*sorted((root / "ipsc").rglob("*.py")), root / "app.py"]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("_tr", "_vt", "N_") \
                    and n.args and isinstance(n.args[0], ast.Constant):
                out.setdefault(n.args[0].value, f"{f.name}:{n.lineno}")
    return out


# --- the files ---------------------------------------------------------------------------------
def fields(s):
    return sorted(re.findall(r"\{[^{}|]*\}", PLURAL.sub("", s)))


asked = texts()
assert len(asked) > 1500, len(asked)
for c in OTHERS:
    t = i18n.table(c)
    missing = [f"{asked[k]} {k[:60]!r}" for k in asked if k not in t]
    assert not missing, f"{c}: {len(missing)} texts not translated: {missing[:5]}"
    assert not set(t) - set(asked), f"{c}: no longer used: {sorted(set(t) - set(asked))[:5]}"
    for k, v in t.items():
        assert v.strip(), f"{c}: empty for {k!r}"
        if PLURAL.search(k):
            assert set(fields(v)) <= set(fields(k)), f"{c}: {k!r} -> {v!r}"
        else:
            assert fields(v) == fields(k), f"{c}: a number or name is lost: {k!r} -> {v!r}"
        assert sorted(re.findall(r"<[^>]*>", k)) == sorted(re.findall(r"<[^>]*>", v)), f"{c}: tags in {k!r} -> {v!r}"
        assert set(re.findall(r"\*\.\w+", k)) == set(re.findall(r"\*\.\w+", v)), f"{c}: file types in {k!r}"
        assert k.count("\n") == 0 or v.count("\n") > 0, f"{c}: line breaks in {k!r}"
print(f"{len(asked)} texts, all there in {', '.join(OTHERS)}")

# --- plurals, order, and what happens without a translation -------------------------------------
say = i18n.look_up
assert say("{0} {0|shot|shots}", "en", (1,)) == "1 shot" and say("{0} {0|shot|shots}", "en", (0,)) == "0 shots"
assert say("{0} {0|shot|shots}", "de", (1,)) == "1 Schuss" and say("{0} {0|shot|shots}", "de", (4,)) == "4 Schüsse"
assert say("{0} {0|shot|shots}", "fr", (0,)) == "0 tir", "French counts nothing as one"
assert say("never heard of {0}", "sv", (7,)) == "never heard of 7", "shown in English rather than failing"
i18n.table("sv")["broken {0}"] = "trasig {5}"
assert say("broken {0}", "sv", (7,)) == "broken 7", "a bad translation shows in English rather than failing"
assert i18n.named("To position 3", lambda s, *a: say(s, "sv", a)) == "Till position 3"
assert [i18n.sentence(t, "de") for t in ("ERSTER SCHUSS", "ABGEGEBEN / NÖTIG", "PAR-ZEIT", "A / C / D / M")] \
    == ["Erster Schuss", "Abgegeben / nötig", "Par-Zeit", "A / C / D / M"], "German nouns keep their capital"
assert i18n.sentence("FIRST SHOT", "en") == "First shot" and i18n.sentence("OFFICIELL TID", "sv") == "Officiell tid"
print("plurals, order, and falling back to English")

# --- the words on the video follow their own setting, and nothing is saved in another language ----
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc import overlay, scoring  # noqa: E402
from ipsc.models import MODE_HUD, Project, Shooter, Track  # noqa: E402
from ipsc.media import VideoInfo  # noqa: E402
import inspect  # noqa: E402
import numpy as np  # noqa: E402

sh = Shooter("Anna", "Berg", discipline="Optics", alpha=6, charlie=2, stage_place=2, stage_place_of=20, combined_place=5,
             combined_place_of=80)
sh.official_time, sh.score = 5.0, 36
t = Track(video_path="x.mp4", shooter=sh, beep_time=1.0)
t.set_shots([2.0, 2.3, 3.0, 3.2, 4.1, 4.4, 5.6, 6.0])
pr = Project(mode=MODE_HUD, tracks=[t], stage_no="4", stage_name="Over the Top", match_name="Demo")
vals = {"path": "x.mp4", "width": 1280, "height": 720, "fps": 30.0, "duration": 9.0, "frames": 270}
info = VideoInfo(**{k: vals.get(k, 0) for k in inspect.signature(VideoInfo).parameters})
before = pr.to_json()
seen = {}
for c in i18n.LANGUAGES:
    i18n.set_video_language(c)
    comp = overlay.Composer(pr, [info])
    f = [np.full((720, 1280, 3), 60, np.uint8)]
    for tau in (-0.5, 3.5, comp.tau_range()[2] - 0.05):
        comp.compose(tau, f)
        seen[c, tau] = bytes(comp.compose(tau, f).constBits())
for c in OTHERS:
    assert sum(seen[c, k] != v for (q, k), v in seen.items() if q == "en" and (c, k) in seen) >= 2, f"{c}: the video is in English"
i18n.set_video_language("en")
assert pr.to_json() == before, "the language found its way into the saved stage"
assert scoring.label("run_time") == "RUN TIME"
assert [overlay._ordinal(n) for n in (1, 2, 3, 4, 11, 22)] == ["1ST", "2ND", "3RD", "4TH", "11TH", "22ND"]
i18n.set_video_language("sv")
assert [overlay._ordinal(n) for n in (1, 2, 3, 11, 21)] == ["1:A", "2:A", "3:E", "11:E", "21:A"]
i18n.set_video_language("en")
print("the video has a language of its own, and files are the same in all of them")

# --- letters the languages need are in the overlay's own font ------------------------------------
from PySide6.QtGui import QFontMetrics  # noqa: E402
from ipsc.theme import default_theme  # noqa: E402
fm = QFontMetrics(overlay.Style(default_theme(), {}).font(40, "xb"))
lost = [x for x in "ÅÄÖåäöÜüßÀÈÉÊËÎÏÔÙÛÇŒàèéêëîïôùûçœÌÒìòÑñÁÍÓÚáíóú¿¡º°ª" if not fm.inFont(x)]
assert not lost, f"not in the font: {lost}"
print("every letter is in the overlay's font")

# --- every window opens, in every language ----------------------------------------------------------
RUN = r'''
import json, os, sys, tempfile
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
from PySide6.QtWidgets import QApplication
app = QApplication([])
from ipsc import i18n
from ipsc.models import *
from ipsc.media import VideoInfo
i18n.install_qt(app)
# Anything on the screen that is still the English text, although there is a translation of it
import re
from PySide6.QtWidgets import *
code = os.environ["IPSC_LANG"]
table = i18n.table(code) if code != "en" else {}
def shape(s):
    return "".join(".+?" if p.startswith("{") else re.escape(p) for p in re.split(r"(\{[^{}]*\})", s))
fixed = {k for k, v in table.items() if k != v} - set(table.values())
moving = [re.compile(shape(k)) for k, v in table.items() if "{" in k and k != v and len(re.sub(r"\{[^{}]*\}|<[^>]*>|\W", "", k)) > 5]
mine = [re.compile(shape(v)) for v in table.values() if "{" in v and len(re.sub(r"\{[^{}]*\}|<[^>]*>|\W", "", v)) > 5]
fixed -= {"Open"}                 # also the name of a division
found = set()
def look(d):
    for q in [d, *d.findChildren(QWidget)]:
        said = [getattr(q, g)() for g in ("text", "toolTip", "title", "windowTitle", "placeholderText") if callable(getattr(q, g, None))]
        if isinstance(q, QComboBox) or isinstance(q, QTabWidget):
            f = q.itemText if isinstance(q, QComboBox) else q.tabText
            said += [f(i) for i in range(q.count())]
        if isinstance(q, QListWidget):
            said += [q.item(i).text() for i in range(q.count())]
        if isinstance(q, QTableWidget):
            said += [i.text() for i in [*(q.item(r, c) for r in range(q.rowCount()) for c in range(q.columnCount())),
                                        *(q.horizontalHeaderItem(c) for c in range(q.columnCount()))] if i]
        for s in said:
            if s in fixed or any(m.fullmatch(s) for m in moving) and not any(m.fullmatch(s) for m in mine):
                found.add(s)
from ipsc.ui.main_window import MainWindow
from ipsc.ui.match_window import MatchWindow
from ipsc.ui.overlay_editor import OverlayEditor
from ipsc.ui.settings_dialog import SettingsDialog
from ipsc.ui.setup_dialog import SetupDialog
from ipsc.ui.paste_dialog import PasteScoresDialog
from ipsc.ui.ssi_dialog import SSIImportDialog
from ipsc.theme import comparison_elements
import inspect
def track(name, d):
    t = Track(video_path="x.mp4", shooter=Shooter(name, "Berg", alpha=6, charlie=2), beep_time=1.0)
    t.shooter.official_time, t.shooter.score = 5.0 + d, 36
    t.set_shots([2.0 + d, 2.3 + d, 3.0 + d, 3.2 + d, 5.1 + d, 5.4 + d, 5.9 + d, 6.0 + d]); t.rejected = [7.0]; t.rejected_why = ["echo"]
    return t
pr = Project(mode=MODE_SBS, tracks=[track("Anna", 0), track("Erik", .3)], stage_name="Over the Top")
pr.theme.elements += comparison_elements()
w = MainWindow(); w.show()
w.project = pr
v = {"path": "x.mp4", "width": 1280, "height": 720, "fps": 30.0, "duration": 9.0, "frames": 270}
w.infos = [VideoInfo(**{k: v.get(k, 0) for k in inspect.signature(VideoInfo).parameters})] * 2
w.aligning = lambda: False
from ipsc.ui.analysis_window import AnalysisWindow
a = AnalysisWindow(w); a.show()
for i in range(a.tabs.count()):
    a.tabs.setCurrentIndex(i); a.reload(); app.processEvents(); look(a)
look(w)
s = SettingsDialog(w)
for d in (s, SetupDialog(pr), MatchWindow(), PasteScoresDialog(None, "Anna", "Berg"), SSIImportDialog("Anna", "Berg")):
    d.show(); app.processEvents(); look(d)
e = OverlayEditor(pr, {}, w.infos, 2.0, w)
for i in range(e.el_list.count()):
    e.el_list.setCurrentRow(i); app.processEvents()
    if e.pr.theme.elements: look(e)
print(json.dumps([s.windowTitle(), a.tabs.tabText(0), s.nav.item(0).text(), sorted(found)]), flush=True)
os._exit(0)
'''
heads = {}
for c in i18n.LANGUAGES:
    p = subprocess.run([sys.executable, "-c", RUN], cwd=root, text=True, capture_output=True, timeout=240, encoding="utf-8",
                       env={**os.environ, "IPSC_LANG": c, "IPSC_VIDEO_LANG": c, "PYTHONIOENCODING": "utf-8"})
    assert p.returncode == 0 and p.stdout.strip() and "Traceback" not in p.stderr, f"{c}: {p.stderr[-1500:]}"
    heads[c] = json.loads(p.stdout.strip().splitlines()[-1])
for c, h in heads.items():
    left = h.pop()
    assert not left, f"{c}: still in English: {left}"
assert len({h[0] for h in heads.values()}) == len(heads), heads
print("every window opens:", heads)
print("OK")
