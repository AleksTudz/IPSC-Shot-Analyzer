"""The app's languages.

English is the original and lives in the code. Every other language is a file in ipsc/lang with the
English text as key. A text that has no translation shows in English, so nothing can fail for the
lack of one.

There are two languages at a time, since many want the app in their own and the film in English:

    tr(text, …)     windows, menus, messages. Chosen once, when the app starts.
    vt(text, …)     what is drawn on the video. Can change while the app is running.

Values go in by number, "{0} of {1}", so that a translation can put them in the order its grammar
wants. For plurals a translation says {0|skott|skotten}: the first when the number is one, the other
when it isn't. Texts are data nowhere: files, settings and comparisons use keys or the English.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable, Dict, Optional

# in the order they are offered, each in its own language
LANGUAGES = {"en": "English", "sv": "Svenska", "de": "Deutsch", "it": "Italiano", "fr": "Français", "es": "Español"}
FOLDER = Path(__file__).resolve().parent / "lang"
_PLURAL = re.compile(r"\{(\d+)\|([^|{}]*)\|([^{}]*)\}")
_tables: Dict[str, Dict[str, str]] = {"en": {}}
_app: Optional[str] = None
_video: Optional[str] = None


def _saved(key: str) -> str:
    try:
        from .learn import data_dir                  # only here: learn uses this module
        return str(json.loads((data_dir() / "settings.json").read_text(encoding="utf-8")).get(key) or "")
    except Exception:                                # noqa: BLE001 - no settings yet, or not readable
        return ""


def system() -> str:
    """The computer's language, if it is one of ours."""
    try:
        from PySide6.QtCore import QLocale
        for name in QLocale.system().uiLanguages():
            if name[:2].lower() in LANGUAGES:
                return name[:2].lower()
            break                                    # their first choice isn't here: English, not their second
    except Exception:                                # noqa: BLE001
        pass
    return "en"


def app_language() -> str:
    global _app
    if _app is None:
        want = os.environ.get("IPSC_LANG") or _saved("language")
        _app = want if want in LANGUAGES else system()
    return _app


def video_language() -> str:
    global _video
    if _video is None:
        set_video_language(os.environ.get("IPSC_VIDEO_LANG") or _saved("video_language") or "en")
    return _video


def set_video_language(code: str) -> None:
    """Anything but a language we have, such as "app", follows the app's own."""
    global _video
    _video = code if code in LANGUAGES else app_language()


def table(code: str) -> Dict[str, str]:
    if code not in _tables:
        try:
            _tables[code] = json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _tables[code] = {}
    return _tables[code]


def _one(n, code: str) -> bool:
    try:
        return abs(float(n)) < 2 if code == "fr" else abs(float(n)) == 1
    except (TypeError, ValueError):
        return False


def look_up(text: str, code: str, args=()) -> str:
    out = table(code).get(text, text)
    if not args:
        return out
    try:
        return _PLURAL.sub(lambda m: m[2] if _one(args[int(m[1])], code) else m[3], out).format(*args)
    except (IndexError, KeyError, ValueError):
        return text.format(*args)


def tr(text: str, *args) -> str:
    """For the app's windows."""
    return look_up(text, app_language(), args)


def vt(text: str, *args) -> str:
    """For what is drawn on the video."""
    return look_up(text, video_language(), args)


def N_(text: str) -> str:
    """Marks a text to be translated where it is shown, not here."""
    return text


def named(text: str, how: Callable[..., str]) -> str:
    """A ready-made name with a number in it, such as "Position 2"."""
    m = re.fullmatch(r"(\D*)(\d+)(\D*)", text)
    return how(f"{m[1]}{{0}}{m[3]}", int(m[2])) if m else how(text)


def lower_first(text: str, code: str = "") -> str:
    """For a name in the middle of a sentence. German nouns keep their capital."""
    return text if (code or app_language()) == "de" else text[:1].lower() + text[1:]


_SMALL_DE = {"im", "nötig", "unten", "viele"}       # words in the German labels that are not nouns


def sentence(text: str, code: str) -> str:
    """A label written in capitals, as ordinary text: "FIRST SHOT" becomes "First shot", "ERSTER SCHUSS" "Erster Schuss"."""
    out = []
    for i, w in enumerate(text.split(" ")):
        small = w.lower()
        if len(w) == 1 or w == "FTDR":
            out.append(w)
        elif i == 0 and code != "de":
            out.append(w.capitalize())
        else:
            out.append(small.title() if code == "de" and (i == 0 or small not in _SMALL_DE) else small)
    return " ".join(out)


def install_qt(app) -> None:
    """Qt's own words: OK, Cancel, Yes, the colour picker."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    if app_language() == "en":
        return
    t = QTranslator(app)
    if t.load(QLocale(app_language()), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(t)
