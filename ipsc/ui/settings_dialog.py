"""File ▸ Settings… – everything about the app that isn't the video being analysed."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ..i18n import N_, tr as _tr
from .. import settings as app_settings
from .. import i18n, learn
from ..learn import data_dir

PAGES = [N_("General"), N_("Detection"), N_("AI shot model"), N_("Sound"), N_("Export"), N_("Overlay"), N_("Saved shooters"),
         N_("Shoot'n Score It")]


def themes_dir() -> Path:
    d = data_dir() / "themes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_theme_file(path: str, project) -> bool:
    """Apply a saved overlay theme (with its logos) to a project."""
    from ..theme import Asset, Theme
    try:
        with open(path, encoding="utf8") as fh:
            data = json.load(fh)
        project.theme = Theme.from_dict(data.get("theme", data))
        for k, a in data.get("assets", {}).items():
            project.assets.setdefault(k, Asset(**a))
        return True
    except Exception:  # noqa: BLE001
        return False


def _note(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet("color:#9ab")
    return lbl


def _slider(lo, hi, val, tip=""):
    s = QSlider(Qt.Horizontal)
    s.setRange(lo, hi)
    s.setValue(val)
    s.setToolTip(tip)
    return s


class SettingsDialog(QDialog):
    def __init__(self, main=None, page: str = "General"):
        super().__init__(main)
        self.setWindowTitle(_tr("Settings"))
        self.main = main
        self.s = app_settings.AppSettings(**app_settings.get().__dict__)      # edit a copy
        self.resize(820, 560)
        outer = QVBoxLayout(self)
        row = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setSpacing(3)
        self.nav.setStyleSheet("QListWidget{font-size:14px} QListWidget::item{padding:6px 8px}")
        self.stack = QStackedWidget()
        row.addWidget(self.nav)
        row.addWidget(self.stack, 1)
        outer.addLayout(row, 1)
        for name, build in zip(PAGES, (self._general, self._detection, self._ai, self._sound, self._export,
                                       self._overlay, self._shooters, self._ssi)):
            self.nav.addItem(QListWidgetItem(_tr(name)))
            w = QWidget()
            lay = QVBoxLayout(w)
            title = QLabel(f"<h3>{_tr(name)}</h3>")
            lay.addWidget(title)
            build(lay)
            lay.addStretch(1)
            self.stack.addWidget(w)
        self.nav.setFixedWidth(max(180, self.nav.sizeHintForColumn(0) + 14))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(PAGES.index(page) if page in PAGES else 0)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)

    # ---------------------------------------------------------------------------- pages
    def _general(self, lay):
        f = QFormLayout()
        self.lang, self.video_lang = QComboBox(), QComboBox()
        self.lang.addItem(_tr("Same as the computer"), "")
        self.video_lang.addItem(_tr("Same as the app"), "app")
        for code, name in i18n.LANGUAGES.items():
            self.lang.addItem(name, code)
            self.video_lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.s.language)))
        self.video_lang.setCurrentIndex(max(0, self.video_lang.findData(self.s.video_language)))
        self.video_lang.setToolTip(_tr("The words on the overlay and the result screen, in new exports and in the preview. "
                                       "Texts you have written yourself are left as they are."))
        f.addRow(_tr("Language"), self.lang)
        f.addRow(_tr("Language on the video"), self.video_lang)
        self.lang_note = QLabel(_tr("The translations are a first version. If something reads oddly, please tell me."))
        self.lang_note.setStyleSheet("color:#9ab")
        self.lang_note.setVisible(i18n.app_language() != "en")
        f.addRow(self.lang_note)
        self.preview = QComboBox()
        for w, lab in ((960, _tr("Smooth (960 px – slower computers)")), (1280, _tr("Balanced (1280 px)")),
                       (1920, _tr("Sharp (1920 px – fast computers)"))):
            self.preview.addItem(lab, w)
        self.preview.setCurrentIndex(max(0, self.preview.findData(self.s.preview_max_w)))
        f.addRow(_tr("Preview quality"), self.preview)
        self.hw = QCheckBox(_tr("Use the graphics card to decode video (faster; turn off if playback shows glitches)"))
        self.hw.setChecked(self.s.hwaccel)
        f.addRow(self.hw)
        self.gpu = QCheckBox(_tr("Use an Nvidia graphics card to export stages"))
        self.gpu.setChecked(self.s.gpu_export)
        self.gpu.setToolTip(_tr("Files usually come out a little larger at the same quality. If the card can't do it, "
                            "the processor takes over by itself. Matches are always exported on the processor."))
        f.addRow(self.gpu)
        self.autosave = QCheckBox(_tr("Keep the open stage saved automatically"))
        self.autosave.setChecked(self.s.autosave)
        self.autosave.setToolTip(_tr("Writes the stage to its file as you work, and keeps a recovery copy of a "
                                 "stage that has never been saved.\n"
                                 "File \u2192 Revert to opened version puts back the file as you opened it."))
        f.addRow(self.autosave)
        self.autosave_secs = QSpinBox()
        self.autosave_secs.setRange(5, 600)
        self.autosave_secs.setSuffix(" s")
        self.autosave_secs.setValue(int(self.s.autosave_secs))
        self.autosave_secs.setToolTip(_tr("At most this often, and only when something has changed."))
        self.autosave.toggled.connect(self.autosave_secs.setEnabled)
        self.autosave_secs.setEnabled(self.s.autosave)
        f.addRow(_tr("    Save at most every"), self.autosave_secs)
        self.like_last = QCheckBox(_tr("Start a new stage with the last stage's shooters, video type and sport"))
        self.like_last.setChecked(self.s.start_like_last)
        f.addRow(self.like_last)
        lay.addLayout(f)
        r = QHBoxLayout()
        r.addWidget(QLabel(_tr("App data (settings, saved shooters, AI, themes, logs):<br><code>{0}</code>",
                               data_dir())), 1)
        b = QPushButton(_tr("Open folder"))
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        r.addWidget(b)
        lay.addLayout(r)

    def _detection(self, lay):
        f = QFormLayout()
        self.sens = _slider(0, 100, self.s.sensitivity, _tr("Higher finds quieter bangs (and more noise)"))
        f.addRow(_tr("Sensitivity"), self.sens)
        self.split = QSpinBox()
        self.split.setRange(60, 500)
        self.split.setSuffix(" ms")
        self.split.setValue(self.s.min_split_ms)
        self.split.setToolTip(_tr("Bangs closer together than this are one shot plus its echo: the loudest is kept."))
        f.addRow(_tr("Shortest split"), self.split)
        self.ask_timer = QCheckBox(_tr("Ask for the shot timer result (time, rounds fired) before analysing"))
        self.ask_timer.setChecked(self.s.ask_timer)
        f.addRow(self.ask_timer)
        self.req_visual = QCheckBox(_tr("Top-down / side-by-side: require visual confirmation (movement / flash)"))
        self.req_visual.setChecked(self.s.require_visual)
        f.addRow(self.req_visual)
        self.recoil = QCheckBox(_tr("HUD: only count bangs where the gun recoils (experimental)"))
        self.recoil.setChecked(self.s.recoil_check)
        self.recoil.setToolTip(_tr("Works on clean 60 fps footage; unreliable on typical 24-30 fps head-cam video."))
        f.addRow(self.recoil)
        self.strict = _slider(0, 100, self.s.recoil_strictness, _tr("Higher = the gun has to flip more clearly"))
        f.addRow(_tr("Recoil strictness"), self.strict)
        self.recoil.toggled.connect(self.strict.setEnabled)
        self.strict.setEnabled(self.s.recoil_check)
        lay.addLayout(f)
        lay.addWidget(_note(_tr("100 ms suits nearly everyone; lower the shortest split only for very fast Open / PCC "
                            "shooters. Changes apply the next time you press Find beep + shots.")))

    def _ai(self, lay):
        self.use_ai = QCheckBox(_tr("Use the AI shot model (it learns from your corrected stages)"))
        self.use_ai.setChecked(self.s.use_ai)
        lay.addWidget(self.use_ai)
        self.learn_edit = QCheckBox(_tr("Learn in the background whenever you correct shots by hand "
                                    "(sound + gun movement, per shooter)"))
        self.learn_edit.setChecked(self.s.learn_while_editing)
        lay.addWidget(self.learn_edit)
        self.auto_teach = QCheckBox(_tr("Also learn from each stage when it's exported"))
        self.auto_teach.setChecked(self.s.auto_teach)
        lay.addWidget(self.auto_teach)
        self.ai_status = _note("")
        lay.addWidget(self.ai_status)
        r = QHBoxLayout()
        self.b_teach = QPushButton(_tr("Learn from this stage now"))
        self.b_teach.setToolTip(_tr("Once the shots of the open stage are correct"))
        self.b_teach.clicked.connect(self._teach)
        b_reset = QPushButton(_tr("Reset AI…"))
        b_reset.clicked.connect(self._reset_ai)
        r.addWidget(self.b_teach)
        r.addWidget(b_reset)
        r.addStretch(1)
        lay.addLayout(r)
        self._refresh_ai()

    def _sound(self, lay):
        from .audio import list_output_devices
        f = QFormLayout()
        self.device = QComboBox()
        outs = list_output_devices()
        default = next((n for n, is_def in outs if is_def), "")
        self.device.addItem(_tr("System default ({0})", default) if default else _tr("System default"), "")
        for name, _ in outs:
            self.device.addItem(name, name)
        i = self.device.findData(self.s.sound_device)
        if i < 0 and self.s.sound_device:
            self.device.addItem(_tr("{0} (not connected)", self.s.sound_device), self.s.sound_device)
            i = self.device.count() - 1
        self.device.setCurrentIndex(max(0, i))
        f.addRow(_tr("Output"), self.device)
        self.quality_snd = QComboBox()
        self.quality_snd.addItem(_tr("Standard (24 kHz copy, works everywhere)"), False)
        self.quality_snd.addItem(_tr("High quality (full copy at the sound card's rate)"), True)
        self.quality_snd.setCurrentIndex(1 if self.s.hq_playback else 0)
        self.quality_snd.setToolTip(_tr("Only what you hear in the app; analysis and exported videos are not affected."))
        f.addRow(_tr("Playback quality"), self.quality_snd)
        self.volume = _slider(0, 100, self.s.volume)
        f.addRow(_tr("Volume"), self.volume)
        lay.addLayout(f)
        b = QPushButton(_tr("Test sound"))
        b.clicked.connect(self._test_sound)
        r = QHBoxLayout()
        r.addWidget(b)
        r.addStretch(1)
        lay.addLayout(r)
        self.sound_result = _note("")
        lay.addWidget(self.sound_result)
        lay.addWidget(_note(_tr("The list shows the outputs your system reports. If High quality gives no sound on "
                            "your computer, use Standard; audio.log in the app data folder records what played.")))

    def _export(self, lay):
        f = QFormLayout()

        def secs(val, hi):
            w = QDoubleSpinBox()
            w.setRange(0, hi)
            w.setDecimals(1)
            w.setSingleStep(0.5)
            w.setSuffix(" s")
            w.setValue(val)
            return w
        self.pre = secs(self.s.preroll, 30)
        self.pre.setToolTip(_tr("Lead-in before the beep, when the export isn't trimmed by hand"))
        self.post = secs(self.s.postroll, 30)
        self.end = secs(self.s.end_hold, 60)
        f.addRow(_tr("Before the beep"), self.pre)
        f.addRow(_tr("After the last shot"), self.post)
        f.addRow(_tr("Result screen visible"), self.end)
        from ..overlay import EFFECTS
        self.end_in = QComboBox()
        self.end_out = QComboBox()
        for k_, lab in EFFECTS:
            self.end_in.addItem(lab, k_)
            self.end_out.addItem(lab, k_)
        self.end_in.setCurrentIndex(max(0, self.end_in.findData(self.s.end_in)))
        self.end_out.setCurrentIndex(max(0, self.end_out.findData(self.s.end_out)))
        self.end_in_ms = QSpinBox()
        self.end_in_ms.setRange(0, 5000)
        self.end_in_ms.setSingleStep(100)
        self.end_in_ms.setSuffix(" ms")
        self.end_in_ms.setValue(self.s.end_in_ms)
        self.end_out_ms = QSpinBox()
        self.end_out_ms.setRange(0, 5000)
        self.end_out_ms.setSingleStep(100)
        self.end_out_ms.setSuffix(" ms")
        self.end_out_ms.setValue(self.s.end_out_ms)
        f.addRow(_tr("…comes in with"), self.end_in)
        f.addRow(_tr("…over"), self.end_in_ms)
        f.addRow(_tr("…leaves with"), self.end_out)
        f.addRow(_tr("…over"), self.end_out_ms)
        self.animate = QCheckBox(_tr("Animate the result screen (effects and bullet holes)"))
        self.animate.setChecked(self.s.end_animate)
        f.addRow(self.animate)
        from ..intro import HUD_EFFECTS, MARKER_EFFECTS
        self.intro_marker = QComboBox()
        for k_, lab in MARKER_EFFECTS:
            self.intro_marker.addItem(lab, k_)
        self.intro_marker.setCurrentIndex(max(0, self.intro_marker.findData(self.s.intro_marker)))
        self.intro_hud = QComboBox()
        for k_, lab in HUD_EFFECTS:
            self.intro_hud.addItem(lab, k_)
        self.intro_hud.setCurrentIndex(max(0, self.intro_hud.findData(self.s.intro_hud)))
        self.intro_ms = QSpinBox()
        self.intro_ms.setRange(0, 8000)
        self.intro_ms.setSingleStep(100)
        self.intro_ms.setSuffix(" ms")
        self.intro_ms.setValue(self.s.intro_ms)
        self.splits_anim = QCheckBox(_tr("Animate each new split as it joins the list"))
        self.splits_anim.setChecked(self.s.splits_anim)
        f.addRow(_tr("Intro over the shooter"), self.intro_marker)
        f.addRow(_tr("Intro along the top"), self.intro_hud)
        f.addRow(_tr("…over"), self.intro_ms)
        f.addRow(self.splits_anim)
        self.holes = QCheckBox(_tr("Shoot the hits into the target as bullet holes"))
        self.holes.setChecked(self.s.holes)
        f.addRow(self.holes)
        self.holes_ms = QSpinBox()
        self.holes_ms.setRange(0, 20000)
        self.holes_ms.setSingleStep(200)
        self.holes_ms.setSuffix(" ms")
        self.holes_ms.setValue(self.s.holes_ms)
        f.addRow(_tr("…all landed after"), self.holes_ms)
        from .. import outputs
        self.preset = QComboBox()
        for p_ in outputs.PRESETS:
            self.preset.addItem(p_.name, p_.key)
        self.preset.setCurrentIndex(max(0, self.preset.findData(self.s.export_preset)))
        self.preset.currentIndexChanged.connect(self._preset_default)
        f.addRow(_tr("Default output"), self.preset)
        self.height = QComboBox()
        for h, lab in outputs.HEIGHTS:
            self.height.addItem(lab, h)
        self.height.setCurrentIndex(max(0, self.height.findData(self.s.max_height)))
        f.addRow(_tr("Resolution"), self.height)
        self.fps_out = QComboBox()
        for v, lab in outputs.FPS_CHOICES:
            self.fps_out.addItem(lab, v)
        self.fps_out.setCurrentIndex(max(0, self.fps_out.findData(self.s.max_fps)))
        f.addRow(_tr("Frame rate"), self.fps_out)
        self.size_mode = QComboBox()
        self.size_mode.addItem(_tr("Quality"), outputs.MODE_QUALITY)
        self.size_mode.addItem(_tr("File size"), outputs.MODE_SIZE)
        self.size_mode.setCurrentIndex(max(0, self.size_mode.findData(self.s.size_mode)))
        f.addRow(_tr("Decide size by"), self.size_mode)
        self.quality = QComboBox()
        for crf, lab in outputs.QUALITIES:
            self.quality.addItem(lab, crf)
        self.quality.setCurrentIndex(max(0, self.quality.findData(self.s.crf)))
        f.addRow(_tr("Quality"), self.quality)
        self.target_mb = QDoubleSpinBox()
        self.target_mb.setRange(1.0, 4000.0)
        self.target_mb.setDecimals(1)
        self.target_mb.setSuffix(_tr(" MB"))
        self.target_mb.setValue(self.s.target_mb)
        f.addRow(_tr("Target size"), self.target_mb)
        self.ghost = _slider(10, 100, int(round(self.s.ghost_opacity * 100)), _tr("Side-by-side ghost: shooter 2's visibility"))
        f.addRow(_tr("Ghost visibility"), self.ghost)
        lay.addLayout(f)
        lay.addWidget(_note(_tr("These are the defaults; you can change them for each export in the Export dialog. "
                            "Videos are never enlarged, so a 1080p source stays 1080p whatever you pick here.")))

    def _preset_default(self, _):
        from .. import outputs
        p_ = outputs.by_key(self.preset.currentData())
        if p_.key == outputs.CUSTOM:
            return
        self.height.setCurrentIndex(max(0, self.height.findData(p_.height)))
        self.fps_out.setCurrentIndex(max(0, self.fps_out.findData(p_.max_fps)))
        self.size_mode.setCurrentIndex(max(0, self.size_mode.findData(p_.mode)))
        self.quality.setCurrentIndex(max(0, self.quality.findData(p_.crf)))
        self.target_mb.setValue(p_.target_mb)

    def _overlay(self, lay):
        f = QFormLayout()
        self.def_theme = QComboBox()
        self._fill_themes()
        f.addRow(_tr("Overlay for new stages"), self.def_theme)
        lay.addLayout(f)
        r = QHBoxLayout()
        b_save = QPushButton(_tr("Save this stage's overlay as a theme…"))
        b_save.clicked.connect(self._save_current_theme)
        b_edit = QPushButton(_tr("Customize this stage's overlay…"))
        b_edit.clicked.connect(self._customize)
        has = bool(self.main and self.main.project)
        b_save.setEnabled(has)
        b_edit.setEnabled(has)
        r.addWidget(b_edit)
        r.addWidget(b_save)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addWidget(_note(_tr("Themes include their logos. Saved themes live in the app data folder, so you can "
                            "copy them to another computer.")))

    def _shooters(self, lay):
        from ..roster import Roster
        self.roster = Roster()
        self.sh_list = QListWidget()
        lay.addWidget(self.sh_list, 1)
        r = QHBoxLayout()
        b_edit = QPushButton(_tr("Edit…"))
        b_edit.clicked.connect(self._edit_shooter)
        b_del = QPushButton(_tr("Delete"))
        b_del.clicked.connect(self._delete_shooter)
        r.addWidget(b_edit)
        r.addWidget(b_del)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addWidget(_note(_tr("Shooters are added when you press OK in Stage setup (with 'Remember this shooter').")))
        self._fill_shooters()

    def _ssi(self, lay):
        from .ssi_dialog import credentials
        self.creds = credentials()
        f = QFormLayout()
        self.api_key = QLineEdit(self.creds.api_key)
        self.api_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.api_key.setPlaceholderText(_tr("Only needed for the hit breakdown (A/C/D/M)"))
        self.email = QLineEdit(self.creds.email)
        f.addRow(_tr("API key"), self.api_key)
        f.addRow(_tr("Email"), self.email)
        lay.addLayout(f)
        r = QHBoxLayout()
        self.ssi_state = QLabel()
        r.addWidget(self.ssi_state, 1)
        self.b_logout = QPushButton(_tr("Log out"))
        self.b_logout.clicked.connect(self._ssi_logout)
        r.addWidget(self.b_logout)
        lay.addLayout(r)
        lay.addWidget(_note(_tr("Public results need no account. Your password is never saved. ") + (
            _tr("The API key and the login are kept in the system keyring.") if self.creds.remembers() else
            _tr("This computer has no keyring to keep them safe in, so the API key and the login are forgotten "
            "when the app closes."))))
        self._ssi_refresh()

    # ---------------------------------------------------------------------------- actions
    def _refresh_ai(self):
        m = self.main
        if m is None or getattr(m, "brain", None) is None:
            self.ai_status.setText(_tr("AI learning is unavailable on this computer."))
            self.b_teach.setEnabled(False)
            return
        from .. import learn
        from ..models import camera_of
        tr0 = m.active_track() if m.project else None
        fam = learn.family_for_camera(camera_of(m.project, tr0)) if tr0 else "hud"
        tr = m.active_track() if m.project else None
        self.ai_status.setText(m.brain.status(fam, learn.shooter_key(tr.shooter) if tr else ""))
        self.b_teach.setEnabled(bool(m.project))

    def _teach(self):
        if self.main:
            self.main.teach_ai(silent=False)
            self._refresh_ai()

    def _reset_ai(self):
        if self.main:
            self.main.reset_ai()
            self._refresh_ai()

    def _test_sound(self):
        if not self.main:
            return
        snd = self.main.sound
        snd.set_device(self.device.currentData() or "")
        snd.volume = self.volume.value() / 100

        def wait(sec):
            import time
            from PySide6.QtWidgets import QApplication
            end = time.perf_counter() + sec
            while time.perf_counter() < end:
                QApplication.processEvents()
                time.sleep(0.01)
        ok, rep = snd.test_tone(wait)
        self.sound_result.setText((_tr("✓ Played through ") if ok else _tr("✗ No sound: ")) + rep)

    def _fill_themes(self):
        self.def_theme.clear()
        self.def_theme.addItem(_tr("Built-in look"), "")
        for p in sorted(themes_dir().glob("*.ipsctheme.json")):
            self.def_theme.addItem(p.name.replace(".ipsctheme.json", ""), str(p))
        i = self.def_theme.findData(self.s.default_theme)
        if i < 0 and self.s.default_theme and os.path.exists(self.s.default_theme):
            self.def_theme.addItem(Path(self.s.default_theme).name, self.s.default_theme)
            i = self.def_theme.count() - 1
        self.def_theme.setCurrentIndex(max(0, i))

    def _save_current_theme(self):
        pr = self.main.project
        name, ok = QInputDialog.getText(self, _tr("Save theme"), _tr("Theme name"), text=pr.theme.name or _tr("My theme"))
        if not ok or not name.strip():
            return
        pr.theme.name = name.strip()
        safe = "".join(ch for ch in name.strip() if ch.isalnum() or ch in " _-.") or "theme"
        path = themes_dir() / f"{safe}.ipsctheme.json"
        with open(path, "w", encoding="utf8") as fh:
            json.dump({"theme": pr.theme.to_dict(), "assets": {k: a.__dict__ for k, a in pr.assets.items()}}, fh)
        self.s.default_theme = str(path) if self.def_theme.currentData() == "" and \
            QMessageBox.question(self, _tr("Save theme"), _tr("Use it for new stages too?")) == QMessageBox.Yes \
            else self.def_theme.currentData()
        self._fill_themes()

    def _customize(self):
        if self.main:
            self.main.customize_overlay()

    def _fill_shooters(self):
        self.sh_list.clear()
        for p in self.roster.sorted():
            divs = ", ".join(f"{sp}: {d}" for sp, d in p.divisions.items() if d)
            it = QListWidgetItem(p.label + (f"  ({divs})" if divs else ""))
            it.setData(Qt.UserRole, p.key)
            self.sh_list.addItem(it)

    def _current_profile(self):
        it = self.sh_list.currentItem()
        return self.roster.find(it.data(Qt.UserRole)) if it else None

    def _edit_shooter(self):
        p = self._current_profile()
        if p is None:
            return
        d = QDialog(self)
        d.setWindowTitle(_tr("Saved shooter"))
        f = QFormLayout(d)
        first, last, disp, club = (QLineEdit(p.first_name), QLineEdit(p.last_name), QLineEdit(p.display_name),
                                   QLineEdit(p.club))
        disp.setPlaceholderText(_tr("automatic (first initial + surname)"))
        pf = QComboBox()
        pf.addItems(["Minor", "Major"])
        pf.setCurrentText(p.power_factor or "Minor")
        for lab, w in ((_tr("First name"), first), (_tr("Last name"), last), (_tr("Name on screen"), disp), (_tr("Club"), club),
                       (_tr("Power factor"), pf)):
            f.addRow(lab, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return
        old = p.key
        p.first_name, p.last_name = first.text().strip(), last.text().strip()
        p.display_name, p.club, p.power_factor = disp.text().strip(), club.text().strip(), pf.currentText()
        if p.key != old:
            self.roster.last = [p.key if k == old else k for k in self.roster.last]
        self.roster.save()
        self._fill_shooters()

    def _delete_shooter(self):
        p = self._current_profile()
        if p and QMessageBox.question(self, _tr("Delete"), _tr("Remove {0} from the saved shooters?", p.label)) == QMessageBox.Yes:
            self.roster.remove(p.key)
            self.roster.save()
            self._fill_shooters()

    def _ssi_refresh(self):
        logged = bool(self.creds.refresh_token)
        self.ssi_state.setText(_tr("✓ Logged in") if logged else _tr("Not logged in (you're asked for your password when needed)"))
        self.b_logout.setVisible(logged)

    def _ssi_logout(self):
        self.creds.forget_login()
        self._ssi_refresh()

    # ---------------------------------------------------------------------------- OK
    def accept(self):
        s = self.s
        was = s.language
        s.language, s.video_language = self.lang.currentData(), self.video_lang.currentData()
        s.preview_max_w = self.preview.currentData()
        s.hwaccel = self.hw.isChecked()
        s.gpu_export = self.gpu.isChecked()
        s.start_like_last = self.like_last.isChecked()
        s.autosave = self.autosave.isChecked()
        s.autosave_secs = int(self.autosave_secs.value())
        s.sensitivity, s.min_split_ms = self.sens.value(), self.split.value()
        s.ask_timer, s.require_visual = self.ask_timer.isChecked(), self.req_visual.isChecked()
        s.recoil_check, s.recoil_strictness = self.recoil.isChecked(), self.strict.value()
        s.use_ai, s.auto_teach = self.use_ai.isChecked(), self.auto_teach.isChecked()
        s.learn_while_editing = self.learn_edit.isChecked()
        s.sound_device, s.volume = self.device.currentData() or "", self.volume.value()
        s.hq_playback = bool(self.quality_snd.currentData())
        s.preroll, s.postroll = self.pre.value(), self.post.value()
        s.end_hold = float(self.end.value())
        s.end_in, s.end_out = self.end_in.currentData(), self.end_out.currentData()
        s.end_in_ms, s.end_out_ms = int(self.end_in_ms.value()), int(self.end_out_ms.value())
        s.holes, s.holes_ms = self.holes.isChecked(), int(self.holes_ms.value())
        s.end_animate = self.animate.isChecked()
        s.intro_marker, s.intro_hud = self.intro_marker.currentData(), self.intro_hud.currentData()
        s.intro_ms, s.splits_anim = int(self.intro_ms.value()), self.splits_anim.isChecked()
        s.end_screen = s.end_in_ms / 1000 + s.end_hold + s.end_out_ms / 1000
        s.max_height, s.crf = self.height.currentData(), self.quality.currentData()
        s.max_fps = self.fps_out.currentData()
        s.size_mode = self.size_mode.currentData()
        s.target_mb = float(self.target_mb.value())
        s.export_preset = self.preset.currentData()
        s.ghost_opacity = self.ghost.value() / 100
        s.default_theme = self.def_theme.currentData() or ""
        # SSI account
        key, mail = self.api_key.text().strip(), self.email.text().strip()
        if (key, mail) != (self.creds.api_key, self.creds.email):
            if mail != self.creds.email:
                self.creds.refresh_token = ""
            self.creds.api_key, self.creds.email = key, mail
            self.creds.save()
        try:
            s.save()
        except OSError as e:
            QMessageBox.warning(self, _tr("Settings"), _tr("Couldn't save the settings:\n{0}", e))
        app_settings.set_current(s)
        i18n.set_video_language(s.video_language)
        if s.language != was:
            QMessageBox.information(self, _tr("Language"), _tr("The new language is used the next time you start the app."))
        super().accept()
