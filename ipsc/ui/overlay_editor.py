"""Overlay editor: live preview + drag/resize, element list, styling, logos & sponsors, end screen."""
from __future__ import annotations

import copy
import html
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from ..i18n import app_language, sentence, tr as _tr, vt as _vt
from .. import applog, compare, scoring
from ..folders import data_dir
from .. import outputs, overlays
from ..overlay import Composer, compose_edit_view, end_elements
from ..theme import (CMP_FIELDS, COMPARE_KINDS, DEFAULT_COLORS, ELEMENT_KINDS, END_KINDS, END_MODES, FITS, WHEN, GAUGE_SHOWS, GAUGE_STYLES,
                     PART_FIELDS, SHAPES, TARGETS, Asset, Element, Theme, comparison_elements, default_elements, default_theme)

IMAGE_FILTER = _tr("Images (*.png *.jpg *.jpeg *.svg *.webp *.bmp)")
COLOR_LABELS = {
    "shooter1": _tr("Shooter 1"), "shooter2": _tr("Shooter 2"), "panel": _tr("Panels"), "card": _tr("End card"), "text": _tr("Text"),
    "label": _tr("Labels"), "ink": _tr("Text on coloured tags"), "shot": _tr("Shot flash / misses"), "fast": _tr("Faster split"),
    "normal": _tr("Normal split"), "slow": _tr("Slow split"), "transition": _tr("Transition"), "reload": _tr("Reload"), "move": _tr("Movement"), "gun": _tr("Weapon change"), "draw": _tr("Draw"),
    "final": _tr("Final time"), "best": _tr("Fastest split"), "zone_a": _tr("Target zone A / −0"), "zone_c": _tr("Target zone C / −1"),
    "zone_d": _tr("Target zone D / −3"),
}


def snap_axis(mine, candidates, thr):
    """How far to nudge a box so one of its edges or its centre lands on a guide.

    `mine` is the box's own three interesting positions along one axis - near edge, centre,
    far edge - and the nearest candidate within `thr` of any of them wins. Returns the nudge
    and the line it snapped to, or (0.0, None) if nothing is close enough.
    """
    best = None
    for m in mine:
        for v in candidates:
            gap = abs(v - m)
            if gap <= thr and (best is None or gap < best[0]):
                best = (gap, v - m, v)
    return (best[1], best[2]) if best else (0.0, None)


# The blocks that ride on the stats bar until the user puts them somewhere themselves.
ANCHORED_KINDS = ("match_name", "stage_name", "placement")


def themes_dir():
    d = data_dir() / "themes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def thumb(asset: Asset, size=40) -> QIcon:
    img = QImage.fromData(asset.bytes())
    if img.isNull():
        return QIcon()
    return QIcon(QPixmap.fromImage(img.scaled(size * 2, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)))


class ColorButton(QPushButton):
    changed = Signal(str)

    def __init__(self, value: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(QSize(54, 24))
        self.value = value
        self._paint()
        self.clicked.connect(self._pick)

    def _paint(self):
        c = QColor(self.value)
        self.setStyleSheet(f"background-color: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()});"
                           "border:1px solid #666; border-radius:3px;")

    def set(self, v):
        self.value = v
        self._paint()

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.value), self, _tr("Choose colour"), QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self.set(c.name(QColor.HexArgb))
            self.changed.emit(self.value)


# ---------------------------------------------------------------------------
class Preview(QWidget):
    """Renders the overlay on a real frame; click to select, drag to move, wheel to resize."""
    selected = Signal(str)
    moved = Signal()

    def __init__(self, editor: "OverlayEditor"):
        super().__init__()
        self.ed = editor
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self.img = None
        self.hits = []
        self._drag = None
        self._guides = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self.render_now)

    def request(self):
        self._timer.start()

    def render_now(self):
        self.hits = []
        self.img = self.ed.render_preview(self.hits)
        self.update()

    def _img_rect(self) -> QRectF:
        if not self.img:
            return QRectF(self.rect())
        k = min(self.width() / self.img.width(), self.height() / self.img.height())
        w, h = self.img.width() * k, self.img.height() * k
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _to_img(self, pos):
        r = self._img_rect()
        k = self.img.width() / r.width()
        return QPointF((pos.x() - r.left()) * k, (pos.y() - r.top()) * k)

    def _to_widget(self, x, y):
        r = self._img_rect()
        k = r.width() / self.img.width()
        return QPointF(r.left() + x * k, r.top() + y * k)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(14, 15, 18))
        if self.img:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self._img_rect(), self.img)
            if self._drag and self.ed.fitting():
                p.setPen(QPen(QColor(90, 220, 255, 150), 1.0, Qt.DotLine))
                r = self._img_rect()
                for x, y, w, h in self.ed.design_boxes():
                    p.drawRect(QRectF(r.left() + x * r.width(), r.top() + y * r.height(), w * r.width(), h * r.height()))
            if self._guides:
                r = self._img_rect()
                pen = QPen(QColor(90, 220, 255), 1.0, Qt.DashLine)
                p.setPen(pen)
                for kind, v in self._guides:
                    if kind == "v":
                        x = self._to_widget(v, 0).x()
                        p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                    else:
                        y = self._to_widget(0, v).y()
                        p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.end()

    def _hit(self, pt):
        """The element under the cursor. The smallest of those that overlap, so that a panel doesn't hide what is on it."""
        on = [q for q in self.hits if q[2].contains(pt) and self.ed.element(q[0]).kind != "design"]
        small = [q for q in on if self.ed.element(q[0]).kind not in ("end_panel", "shape")]
        return (small or on)[-1] if on else None

    def mousePressEvent(self, e):
        if not self.img:
            return
        pt = self._to_img(e.position())
        h = self._hit(pt)
        if h:
            eid, ridx, r0 = h
            el = self.ed.element(eid)
            self.selected.emit(eid)
            reg = self.ed.region_rect(ridx)
            rw, rh = max(1.0, reg.width()), max(1.0, reg.height())
            off_x = {"left": 0.0, "center": r0.width() / 2, "right": r0.width()}.get(el.align, 0.0)
            off_y = r0.height() if el.valign == "bottom" else 0.0
            # Dragging one of the blocks that rides on the stats bar means the user wants it
            # somewhere else, so it stops being anchored. Its x and y have been ignored while
            # it was anchored, so they are set from where it is actually drawn - otherwise it
            # would jump back to a stale position the moment it came loose.
            if el.params.get("anchor", "bar") == "bar" and el.kind in ANCHORED_KINDS:
                el.params["anchor"] = "free"
                el.x = round((r0.left() + off_x - reg.left()) / rw, 4)
                el.y = round((r0.top() + off_y - reg.top()) / rh, 4)
            self._drag = dict(el=el, p0=pt, r0=QRectF(r0), ridx=ridx, rw=rw, rh=rh,
                              off=(off_x, off_y), origin=(reg.left(), reg.top()))
        else:
            self.selected.emit("")

    def _snap_lines(self, d):
        """Edges and centres worth lining up with: every other element's, and the frame's."""
        ox, oy = d["origin"]
        rw, rh = d["rw"], d["rh"]
        m = 0.023 * rw
        vs = [ox, ox + m, ox + rw / 2, ox + rw - m, ox + rw]
        hs = [oy, oy + 0.023 * rh, oy + rh / 2, oy + rh - 0.023 * rh, oy + rh]
        for eid, ridx, r in self.hits:
            if ridx != d["ridx"] or eid == d["el"].id:
                continue
            vs += [r.left(), r.center().x(), r.right()]
            hs += [r.top(), r.center().y(), r.bottom()]
        return vs, hs

    def mouseMoveEvent(self, e):
        if not self.img:
            return
        pt = self._to_img(e.position())
        d = self._drag
        if d:
            el, r0 = d["el"], d["r0"]
            x = r0.left() + (pt.x() - d["p0"].x())
            y = r0.top() + (pt.y() - d["p0"].y())
            w, h = r0.width(), r0.height()
            self._guides = []
            if not (e.modifiers() & Qt.AltModifier):       # hold Alt to place it freely
                thr = max(4.0, self.img.width() / 220.0)
                vs, hs = self._snap_lines(d)
                dx, line = snap_axis((x, x + w / 2, x + w), vs, thr)
                if line is not None:
                    x += dx
                    self._guides.append(("v", line))
                dy, line = snap_axis((y, y + h / 2, y + h), hs, thr)
                if line is not None:
                    y += dy
                    self._guides.append(("h", line))
            ox, oy = d["origin"]
            off_x, off_y = d["off"]
            d["at"] = QRectF(x, y, w, h)
            el.x = round(min(1.0, max(0.0, (x + off_x - ox) / d["rw"])), 4)
            el.y = round(min(1.0, max(0.0, (y + off_y - oy) / d["rh"])), 4)
            self.moved.emit()
            self.request()
        else:
            self.setCursor(Qt.SizeAllCursor if self._hit(pt) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        if d and "at" in d and self.ed.fitting() and not (e.modifiers() & Qt.AltModifier):
            self._into_box(d)
        if self._guides:
            self._guides = []
            self.update()

    def _into_box(self, d):
        """Let go over an empty box in the design: in the middle of it, as large as there is room for."""
        el, at, (ox, oy) = d["el"], d["at"], d["origin"]
        c, W, H = at.center(), self.img.width(), self.img.height()
        for x, y, w, h in self.ed.design_boxes():
            b = QRectF(x * W, y * H, w * W, h * H)
            if b.contains(c) and at.width() > 0 and at.height() > 0 and el.kind != "shape":
                k = min(0.90 * b.width() / at.width(), 0.84 * b.height() / at.height())
                k = min(4.0, max(0.2, el.scale * k)) / el.scale
                el.scale = round(el.scale * k, 3)
                el.align, el.valign = "center", "top"
                el.x = round((b.center().x() - ox) / d["rw"], 4)
                el.y = round((b.center().y() - at.height() * k / 2 - oy) / d["rh"], 4)
                self.selected.emit(el.id)
                self.moved.emit()
                self.request()
                return

    def wheelEvent(self, e):
        if not self.img:
            return
        h = self._hit(self._to_img(e.position()))
        if not h:
            return
        el = self.ed.element(h[0])
        f = 1.08 if e.angleDelta().y() > 0 else 1 / 1.08
        if el.kind == "shape":
            el.params["w"] = round(el.params.get("w", 0.3) * f, 4)
            el.params["h"] = round(el.params.get("h", 0.07) * f, 4)
        else:
            el.scale = round(min(4.0, max(0.2, el.scale * f)), 3)
        self.selected.emit(el.id)
        self.moved.emit()
        self.request()


# ---------------------------------------------------------------------------
HF_ONLY = ("hf_gauge", "placement", "guns")


def shown_in(project, theme, asset_id: str) -> list:
    """The places an image is to be seen, as the overlay is now."""
    on, out = [e for e in theme.elements if e.enabled], []
    for t in project.tracks[:2 if project.mode == "sbs" else 1]:
        sh, e = t.shooter, theme.end
        plates = [q for q in on if q.kind == "name_plate"]
        if sh.logo_id == asset_id:
            out += [_tr("on the name plate")] if any(q.params.get("logo") == "shooter_logo" for q in plates) else []
            out += [_tr("as a logo on the video")] if any(q.kind == "logo" and q.params.get("source", "shooter_logo") == "shooter_logo" for q in on) else []
            out += [_tr("on the end screen")] if e.show_logo else []
        if sh.club_logo_id == asset_id:
            out += [_tr("on the name plate")] if any(q.params.get("club_logo", True) or q.params.get("logo") == "club_logo" for q in plates) else []
            out += [_tr("as a logo on the video")] if any(q.kind == "logo" and q.params.get("source") == "club_logo" for q in on) else []
            out += [_tr("on the end screen")] if e.show_logo else []
        if asset_id in sh.sponsor_ids:
            out += [_tr("in the sponsor spots")] if any(q.kind == "sponsors" and q.params.get("source", "shooter") == "shooter" for q in on) else []
            out += [_tr("among the sponsors on the end screen")] if e.show_sponsors else []
    here = "asset:" + asset_id
    out += [_tr("on the name plate")] if any(q.kind == "name_plate" and q.params.get("logo") == here for q in on) else []
    out += [_tr("as a logo on the video")] if any(q.kind == "logo" and q.params.get("source") == here for q in on) else []
    out += [_tr("in the sponsor spots")] if any(q.kind == "sponsors" and q.params.get("source") == "chosen" and asset_id in q.params.get("ids", ()) for q in on) else []
    out += [_tr("as the target on the end screen")] if theme.end.target == "custom" and theme.end.custom_target == asset_id else []
    return list(dict.fromkeys(out))


class OverlayEditor(QDialog):
    def __init__(self, project, readers, infos, tau_hint: float = 2.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Customize overlay"))
        self.resize(1500, 900)
        self.pr = copy.deepcopy(project)           # edited copy; applied on OK
        self.kept = self.pr.export.preset, self.pr.export.aspect, self.pr.export.end_show
        self.pr.export.end_show = True
        self.sets = {"": self.pr.theme, **self.pr.overlays}         # one for every format, and those with their own
        self.cur = ""
        self.pr.export.aspect = ""
        self._boxes = ("", [])
        self.readers, self.infos = readers, infos
        self.sel = ""
        self._building = False
        start, end_action, _ = Composer(self.pr, infos).tau_range()
        self.t_lo, self.t_hi = start, end_action

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr("Overlay for")))
        self.fmt = QComboBox()
        self.fmt.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.fmt.activated.connect(lambda _i: self.show_format(self.fmt.currentData()))
        row.addWidget(self.fmt)
        self.add_fmt = QPushButton(_tr("Add one for a format"))
        self.add_fmt.setToolTip(_tr("Give an export preset an overlay of its own. It is used by itself when you export with that preset."))
        self.add_fmt.setMenu(QMenu(self.add_fmt))
        row.addWidget(self.add_fmt)
        self.del_fmt = QPushButton(_tr("Remove"))
        self.del_fmt.clicked.connect(self.remove_format)
        row.addWidget(self.del_fmt)
        row.addStretch(1)
        self.fit_boxes = QCheckBox(_tr("Fit into the boxes of my design"))
        self.fit_boxes.setToolTip(_tr("Drop an element on an empty box in your design, and it is centred there in the size that fits"))
        self.fit_boxes.setChecked(True)
        row.addWidget(self.fit_boxes)
        lv.addLayout(row)
        self.preview = Preview(self)
        self.preview.selected.connect(self.select)
        self.preview.moved.connect(self._sync_geometry)
        lv.addWidget(self.preview, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr("Preview moment")))
        self.t_slider = QSlider(Qt.Horizontal)
        self.t_slider.setRange(0, 1000)
        tau = min(max(tau_hint, self.t_lo), self.t_hi)
        self.t_slider.setValue(int(1000 * (tau - self.t_lo) / max(1e-6, self.t_hi - self.t_lo)))
        self.t_slider.valueChanged.connect(lambda _: self.preview.request())
        row.addWidget(self.t_slider, 1)
        self.show_end = QCheckBox(_tr("Show end screen"))
        self.show_end.toggled.connect(self._end_shown)
        row.addWidget(self.show_end)
        lv.addLayout(row)
        hint = QLabel(_tr("Click an element to select it · drag to move · mouse wheel to resize"))
        hint.setStyleSheet("color:#8a8f9c")
        lv.addWidget(hint)
        split.addWidget(left)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._elements_tab(), _tr("Elements"))
        self.tabs.addTab(self._style_tab(), _tr("Style"))
        self.tabs.addTab(self._assets_tab(), _tr("Logos && sponsors"))
        self.tabs.addTab(self._end_tab(), _tr("End screen"))
        self.tabs.setMinimumWidth(470)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 1)

        outer = QVBoxLayout(self)
        outer.addWidget(split, 1)
        bottom = QHBoxLayout()
        for txt, fn, tip in (
                (_tr("Export overlay…"), self.save_theme, _tr("Save everything here as one JSON file, with its pictures")),
                (_tr("Import overlay…"), self.load_theme, _tr("Open an overlay from a JSON file, or a picture of your own design")),
                (_tr("Keep for the shooter"), self.keep, _tr("Put it in the shooter's folder. It is then used by itself for their stages "
                                                             "and for that format")),
                (_tr("Open folder"), self.open_folder, _tr("The shooter's folder with overlays")),
                (_tr("Reset to default"), self.reset_theme, "")):
            b = QPushButton(txt)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bottom.addWidget(b)
        bottom.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        outer.addLayout(bottom)
        self._fill_formats()
        self.refresh_all()

    # ------------------------------------------------------------------ helpers
    @property
    def theme(self) -> Theme:
        return self.pr.theme

    # --- one overlay for each format
    def _fill_formats(self):
        self.fmt.clear()
        self.fmt.addItem(_tr("Every format"), "")
        menu = self.add_fmt.menu()
        menu.clear()
        for p in outputs.PRESETS:
            if p.key in self.sets:
                self.fmt.addItem(p.name, p.key)
            elif p.key != outputs.CUSTOM:
                menu.addAction(p.name, lambda k=p.key: self.add_format(k))
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(self.cur)))
        self.del_fmt.setEnabled(bool(self.cur))

    def show_format(self, key: str):
        self.sets[self.cur] = self.pr.theme
        self.cur = key
        self.pr.theme = self.sets[key]
        self.pr.export.aspect = self.pr.theme.canvas
        self.sel = ""
        self._fill_formats()
        self.refresh_all()

    def add_format(self, key: str):
        """It starts as a copy of the one for every format, laid out anew when the shape is another."""
        self.sets[self.cur] = self.pr.theme
        base, canvas = self.sets[""], overlays.canvas_of(key)
        t = copy.deepcopy(base) if base.canvas == canvas else overlays.for_shape(base, canvas)
        self.sets[key] = t
        self.show_format(key)

    def remove_format(self):
        if self.cur:
            gone, self.cur = self.cur, ""
            self.pr.theme = self.sets[""]
            del self.sets[gone]
            self.show_format("")

    def done(self, result):
        self.sets[self.cur] = self.pr.theme
        self.pr.theme = self.sets[""]
        self.pr.overlays = {k: t for k, t in self.sets.items() if k}
        self.pr.export.preset, self.pr.export.aspect, self.pr.export.end_show = self.kept
        super().done(result)

    # --- a design of your own
    def design_boxes(self):
        d = next((e for e in self.els if e.kind == "design" and e.enabled), None)
        aid = (d.params.get("source") or "")[6:] if d else self.theme.end.image if self.on_end() and \
            self.theme.end.background == "image" else ""
        if self._boxes[0] != aid:
            a = self.pr.assets.get(aid)
            self._boxes = (aid, overlays.boxes(QImage.fromData(a.bytes())) if a else [])
        return self._boxes[1] if d is None or d.params.get("fit", "stretch") == "stretch" else []

    def fitting(self) -> bool:
        return self.fit_boxes.isChecked() and bool(self.design_boxes())

    def add_design(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Your own design"), "", IMAGE_FILTER)
        if f:
            self.use_design(f)

    def use_design(self, path: str) -> bool:
        a = Asset.from_file(path)
        if QImage.fromData(a.bytes()).isNull():
            QMessageBox.warning(self, _tr("Image"), _tr("Couldn't read {0} as an image.", os.path.basename(path)))
            return False
        self.pr.assets[a.id] = a
        el = overlays.design(a.id)
        self.theme.elements.insert(0, el)
        self.sel = el.id
        self.refresh_all()
        return True

    # --- the elements that are being edited: those on the video, or those on a result screen arranged by hand
    def on_end(self) -> bool:
        return self.theme.end.mode == "free" and self.show_end.isChecked()

    @property
    def els(self):
        return self.theme.end.elements if self.on_end() else self.theme.elements

    def _end_shown(self, _on):
        self.sel = ""
        self._fill_element_list()
        self.preview.request()

    def element(self, eid):
        for e in self.els:
            if e.id == eid:
                return e
        return None

    def tau(self):
        return self.t_lo + (self.t_hi - self.t_lo) * self.t_slider.value() / 1000

    def region_size(self, ridx):
        r = self.region_rect(ridx)
        return r.width(), r.height()

    def region_rect(self, ridx) -> QRectF:
        """Where this video's picture sits in the composed frame, in preview pixels.

        Needed as well as its size because an element can be positioned by something other
        than its own x/y - the blocks that ride on the stats bar are - and turning a drawn
        rectangle back into an x and a y takes the origin it was measured from.
        """
        comp = Composer(self.pr, self.infos)
        scale = self._preview_scale(comp)
        if ridx < 0:
            return QRectF(0, 0, comp.W * scale, comp.H * scale)
        if self.pr.mode == "sbs":
            regs = comp.regions(comp.W * scale, comp.H * scale, scale)
            return QRectF(regs[min(ridx, len(regs) - 1)])
        return QRectF(0, 0, comp.W * scale, comp.H * scale)

    def _preview_scale(self, comp):
        return min(1.0, 1280 / max(comp.W, comp.H))

    def render_preview(self, hits):
        comp = Composer(self.pr, self.infos)
        tau = self.tau()
        n = 2 if self.pr.mode == "sbs" else 1
        frames = [self.readers[i].frame_at(comp.src_time(i, tau)) for i in range(n)]
        return comp.compose(tau, frames, self._preview_scale(comp), hits=hits, selected=self.sel,
                            force_end=(self.show_end.isChecked() and comp.has_end()) or None)

    def refresh_all(self):
        self._fill_element_list()
        self._load_style()
        self._fill_assets()
        self._load_end()
        self.fit_boxes.setVisible(bool(self.design_boxes()))
        self.preview.request()

    def changed(self):
        self.fit_boxes.setVisible(bool(self.design_boxes()))
        if hasattr(self, "where"):
            self._say_where()
        if not self._building:
            self.preview.request()

    def _metric_combo(self, current: str, allow_none=False, allow_auto=False) -> QComboBox:
        cb = QComboBox()
        if allow_auto:
            cb.addItem(_tr("(automatic)"), "")
        if allow_none:
            cb.addItem(_tr("(none)"), "")
        for m in scoring.METRICS.values():
            if m.key == current or scoring.suits(m.key, self.pr.sport, self.theme.end.target):
                cb.addItem(f"{_tr(m.group)} — {_tr(m.label)}", m.key)
        i = cb.findData(current)
        cb.setCurrentIndex(max(0, i))
        return cb

    def _image_combo(self, current: str, include_shooter=True) -> QComboBox:
        cb = QComboBox()
        cb.addItem(_tr("(none)"), "")
        if include_shooter:
            cb.addItem(_tr("Shooter's own logo"), "shooter_logo")
            cb.addItem(_tr("Shooter's club logo"), "club_logo")
        for a in self.pr.assets.values():
            cb.addItem(thumb(a), a.name, "asset:" + a.id)
        cb.setCurrentIndex(max(0, cb.findData(current)))
        return cb

    # ------------------------------------------------------------------ elements tab
    def _elements_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.el_list = QListWidget()
        self.el_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.el_list.currentRowChanged.connect(self._list_selected)
        self.el_list.itemChanged.connect(self._item_toggled)
        self.el_list.model().rowsMoved.connect(self._rows_moved)
        self.where_lab = QLabel()
        v.addWidget(self.where_lab)
        v.addWidget(self.el_list, 2)
        row = QHBoxLayout()
        add = QPushButton(_tr("Add ▾"))
        menu = QMenu(add)
        menu.aboutToShow.connect(lambda: self._fill_add(menu))
        add.setMenu(menu)
        for b in (add,):
            row.addWidget(b)
        for txt, fn in ((_tr("Duplicate"), self.dup_element), (_tr("Remove"), self.remove_element)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.props_box = QGroupBox(_tr("Selected element"))
        self.props_layout = QVBoxLayout(self.props_box)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.props_box)
        v.addWidget(sc, 3)
        return w

    def _fill_add(self, menu):
        menu.clear()
        if self.on_end():
            for k, label in END_KINDS.items():
                menu.addAction(label, lambda k=k: self.add_element(k))
            menu.addSeparator()
            for k in ("metric", "text", "logo", "shape", "guns"):
                menu.addAction(ELEMENT_KINDS[k], lambda k=k: self.add_element(k))
            return
        both = None
        for k, label in ELEMENT_KINDS.items():
            if k == "design":
                menu.addAction(label, self.add_design)
                continue
            if k in COMPARE_KINDS:
                if self.pr.mode != "sbs":
                    continue
                if both is None:
                    both = menu.addMenu(_tr("Comparison between shooters"))
                    both.addAction(_tr("All of it, laid out"), self.add_comparison)
                    both.addSeparator()
                both.addAction(label.partition(": ")[2].capitalize(), lambda k=k: self.add_element(k))
                continue
            if k == "gap" and self.pr.mode != "sbs" or k in HF_ONLY and not scoring.is_hit_factor(self.pr.sport):
                continue                                # there is nothing it could show here
            menu.addAction(label, lambda k=k: self.add_element(k))

    def _fill_element_list(self):
        self._building = True
        self.where_lab.setText(_tr("Elements on the result screen") if self.on_end() else
                               _tr("Elements (tick to show; drag to change which is drawn on top)"))
        self.el_list.clear()
        for e in self.els:
            it = QListWidgetItem(e.title())
            it.setData(Qt.UserRole, e.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Checked if e.enabled else Qt.Unchecked)
            self.el_list.addItem(it)
            if e.id == self.sel:
                self.el_list.setCurrentItem(it)
        self._building = False
        self._build_props()

    def _list_selected(self, row):
        if self._building or row < 0:
            return
        self.sel = self.el_list.item(row).data(Qt.UserRole)
        self._build_props()
        self.preview.request()

    def _item_toggled(self, it):
        if self._building:
            return
        el = self.element(it.data(Qt.UserRole))
        if el:
            el.enabled = it.checkState() == Qt.Checked
            self.preview.request()

    def _rows_moved(self, *a):
        order = [self.el_list.item(i).data(Qt.UserRole) for i in range(self.el_list.count())]
        self.els.sort(key=lambda e: order.index(e.id) if e.id in order else 999)
        self.preview.request()

    def select(self, eid):
        self.sel = eid
        self._building = True
        for i in range(self.el_list.count()):
            if self.el_list.item(i).data(Qt.UserRole) == eid:
                self.el_list.setCurrentRow(i)
        if not eid:
            self.el_list.clearSelection()
        self._building = False
        self._build_props()
        self.preview.request()

    def add_element(self, kind):
        defaults = {
            "metric": dict(params={"metric": "hit_factor"}, x=0.986, y=0.5, align="right"),
            "text": dict(params={"text": "{name} · {club}", "size": 28, "background": True}, x=0.5, y=0.5,
                         align="center"),
            "logo": dict(params={"source": "club_logo", "height": 90}, x=0.02, y=0.75),
            "sponsors": dict(params={"source": "shooter", "layout": "row", "height": 60, "title": "SPONSORS"},
                             x=0.5, y=0.8, align="center"),
            "shape": dict(params={"name": "bar", "w": 0.3, "h": 0.06, "fill": "panel"}, x=0.35, y=0.45),
            "stats_bar": dict(params={"slots": ["shots", "shot_time", "split"]}, x=0.5, y=0.6, align="center"),
            "guns": dict(params={"label": "WEAPONS"}, x=0.986, y=0.42, align="right"),
            "reload": dict(params={"label": "RELOAD"}, x=0.986, y=0.42, align="right"),
            "hf_gauge": dict(params={"style": "speedometer"}, x=0.986, y=0.16, align="right"),
        }.get(kind, dict(x=0.4, y=0.4))
        if kind in END_KINDS:
            defaults = dict(x=0.5, y=0.5, align="center", scale=0.9, params={"box": 0} if kind == "end_stat" else {})
        ready = next((e for e in comparison_elements() if e.kind == kind), None)
        el = ready or Element(kind, **defaults)
        if kind == "cmp_shots" and self.pr.mode != "sbs":        # clear of the hands and the bottom bar
            el.x, el.y, el.params["w"] = 0.023, 0.70, 0.55
        self.els.append(el)
        self.sel = el.id
        self._fill_element_list()
        if kind in COMPARE_KINDS:
            self._line_up()
        self.preview.request()

    def add_comparison(self):
        """All the comparison elements at once. What stands where they go is unticked, not removed."""
        for e in self.theme.elements:
            if e.kind in ("splits_list", "stats_bar", "gap", "match_name", "stage_name", "placement", "sponsors", "hf_gauge") \
                    or e.kind == "cmp_shots" or e.kind in COMPARE_KINDS:
                e.enabled = False
        new = comparison_elements()
        self.theme.elements += new
        self.sel = new[0].id
        self._fill_element_list()
        self._line_up()
        self.preview.request()

    def _line_up(self):
        """Comparing places needs the two bays lined up; the main window does that in the background."""
        main = self.parent()
        if hasattr(main, "_ensure_alignment"):
            main._ensure_alignment(asked=True)
            self._waiting = QTimer(self)
            self._waiting.setInterval(500)
            self._waiting.timeout.connect(self._lined_up)
            self._waiting.start()

    def _lined_up(self):
        if not self.parent().aligning():
            self._waiting.stop()
            self.preview.request()

    def dup_element(self):
        el = self.element(self.sel)
        if not el:
            return
        d = copy.deepcopy(el)
        from ..theme import new_id
        d.id = new_id()
        d.x, d.y = min(1, el.x + 0.03), min(1, el.y + 0.03)
        self.els.append(d)
        self.sel = d.id
        self._fill_element_list()
        self.preview.request()

    def remove_element(self):
        el = self.element(self.sel)
        if el:
            self.els.remove(el)
            self.sel = ""
            self._fill_element_list()
            self.preview.request()

    def _sync_geometry(self):
        el = self.element(self.sel)
        if el and hasattr(self, "_geo"):
            self._building = True
            for key, wdg in self._geo.items():
                wdg.setValue(getattr(el, key) if key in ("x", "y", "scale") else el.params.get(key, 0))
            self._building = False

    def _build_props(self):
        lay = self.props_layout
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        el = self.element(self.sel)
        if not el:
            lay.addWidget(QLabel(_tr("Select an element in the list or click it in the preview.")))
            return
        box = QWidget()
        f = QFormLayout(box)
        self._geo = {}
        P = el.params

        def dspin(val, lo, hi, step, cb, dec=3):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(dec)
            sp.setSingleStep(step)
            sp.setValue(val)
            sp.valueChanged.connect(lambda v: (cb(v), self.changed()))
            return sp

        def ispin(val, lo, hi, cb):
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(int(val))
            sp.valueChanged.connect(lambda v: (cb(v), self.changed()))
            return sp

        def check(val, cb, text=""):
            c = QCheckBox(text)
            c.setChecked(bool(val))
            c.toggled.connect(lambda v: (cb(v), self.changed()))
            return c

        def line(val, cb):
            le = QLineEdit(val)
            le.textChanged.connect(lambda v: (cb(v), self.changed()))
            return le

        def combo(items, cur, cb):
            c = QComboBox()
            for k, lab in items:
                c.addItem(lab, k)
            c.setCurrentIndex(max(0, c.findData(cur)))
            c.currentIndexChanged.connect(lambda _: (cb(c.currentData()), self.changed()))
            return c

        def setp(k):
            return lambda v: P.__setitem__(k, v)

        def color_pick(key, default):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            keys = [("shooter", _tr("Shooter colour")), ("panel", _tr("Panel")), ("text", _tr("Text")), ("label", _tr("Label")),
                    ("ink", _tr("Ink")), ("card", _tr("Card")), ("custom", _tr("Custom…"))]
            cur = P.get(key, default)
            cb = QComboBox()
            for k, lab in keys:
                cb.addItem(lab, k)
            cb.setCurrentIndex(max(0, cb.findData("custom" if str(cur).startswith("#") else cur)))
            btn = ColorButton(cur if str(cur).startswith("#") else "#FFFFFFFF")
            btn.setVisible(str(cur).startswith("#"))

            def on_combo(_):
                k = cb.currentData()
                btn.setVisible(k == "custom")
                P[key] = btn.value if k == "custom" else k
                self.changed()
            cb.currentIndexChanged.connect(on_combo)
            btn.changed.connect(lambda v: (P.__setitem__(key, v), self.changed()))
            h.addWidget(cb)
            h.addWidget(btn)
            return row

        f.addRow(QLabel(f"<b>{el.title()}</b>"))
        self._geo["x"] = dspin(el.x, 0, 1, 0.005, lambda v: setattr(el, "x", v))
        self._geo["y"] = dspin(el.y, 0, 1, 0.005, lambda v: setattr(el, "y", v))
        f.addRow(_tr("Position X (0–1)"), self._geo["x"])
        f.addRow(_tr("Position Y (0–1)"), self._geo["y"])
        f.addRow(_tr("Anchor"), combo([("left", _tr("Left edge")), ("center", _tr("Centre")), ("right", _tr("Right edge"))], el.align,
                                 lambda v: setattr(el, "align", v)))
        f.addRow(_tr("Vertical anchor"), combo([("top", _tr("Top edge")), ("bottom", _tr("Bottom edge"))], el.valign,
                                          lambda v: setattr(el, "valign", v)))
        if el.kind != "shape":
            self._geo["scale"] = dspin(el.scale, 0.2, 4, 0.05, lambda v: setattr(el, "scale", v), 2)
            f.addRow(_tr("Size"), self._geo["scale"])
        # Every element can be dressed on its own: the whole box bigger or smaller with Size,
        # the lettering inside it with Text size, and its colours independently of the theme.
        f.addRow(_tr("Text size"), dspin(P.get("text_scale", 1.0), 0.4, 3.0, 0.05, setp("text_scale"), 2))
        f.addRow(_tr("Text colour"), color_pick("color", "text"))
        f.addRow(_tr("Label colour"), color_pick("label_color", "label"))
        f.addRow(_tr("Panel colour"), color_pick("panel", "panel"))
        f.addRow(_tr("Accent colour"), color_pick("accent_color", "shooter"))
        k = el.kind
        if not self.on_end():
            f.addRow(_tr("Show it"), combo(list(WHEN.items()), P.get("when", "always"), setp("when")))
        if k == "design":
            cb = self._image_combo(P.get("source", ""), False)
            cb.currentIndexChanged.connect(lambda _: (P.__setitem__("source", cb.currentData()), self.changed()))
            f.addRow(_tr("Picture"), cb)
            f.addRow(_tr("Fit"), combo(list(FITS.items()), P.get("fit", "stretch"), setp("fit")))
            f.addRow(_tr("Opacity"), dspin(P.get("opacity", 1.0), 0, 1, 0.05, setp("opacity"), 2))
        elif k == "end_title":
            f.addRow(_tr("Text"), line(P.get("text", ""), setp("text")))
        elif k == "end_stat":
            cb = self._metric_combo(P.get("metric", ""), allow_auto=True)
            cb.currentIndexChanged.connect(lambda _: (P.__setitem__("metric", cb.currentData()), self.changed()))
            f.addRow(_tr("Metric"), cb)
            f.addRow(check(P.get("filled", False), setp("filled"), _tr("Filled with the shooter's colour")))
            f.addRow(_tr("Width"), dspin(P.get("w", 236.0), 120, 732, 10, setp("w"), 0))
        elif k in ("end_name", "end_info", "end_chips", "end_rows", "end_sponsors"):
            f.addRow(_tr("Width"), dspin(P.get("w", 732.0), 200, 1600, 10, setp("w"), 0))
            if k == "end_rows":
                f.addRow(QLabel(_tr("Tick and drag to order")))
                f.addRow(self._rows_pick(P))
        elif k == "end_panel":
            f.addRow(_tr("Width"), dspin(P.get("w", 800.0), 100, 2400, 10, setp("w"), 0))
            f.addRow(_tr("Height"), dspin(P.get("h", 960.0), 60, 2400, 10, setp("h"), 0))
        elif k == "name_plate":
            f.addRow(check(P.get("background", True), setp("background"), _tr("Own background panel")))
            f.addRow(check(P.get("show_division", True), setp("show_division"), _tr("Show division")))
            f.addRow(check(P.get("show_club", True), setp("show_club"), _tr("Show club")))
            f.addRow(check(P.get("club_logo", True), setp("club_logo"), _tr("Club logo next to the club name")))
            cb = self._image_combo(P.get("logo", ""))
            cb.currentIndexChanged.connect(lambda _: (P.__setitem__("logo", cb.currentData()), self.changed()))
            f.addRow(_tr("Logo before the name"), cb)
        elif k == "clock":
            f.addRow(check(P.get("background", True), setp("background"), _tr("Own background panel")))
            f.addRow(_tr("Label"), line(_vt(P.get("label", "RUN TIME")), setp("label")))
            f.addRow(_tr("Decimals"), ispin(P.get("decimals", 3), 1, 3, setp("decimals")))
            f.addRow(check(P.get("status", True), setp("status"), _tr("Show READY / LIVE / FINAL")))
        elif k == "shot_timeline":
            self._geo["w"] = dspin(P.get("w", 0.972), 0.1, 1, 0.01, setp("w"))
            f.addRow(_tr("Width (part of screen)"), self._geo["w"])
            f.addRow(_tr("Caption"), line(_vt(P.get("caption", "SHOTS")), setp("caption")))
            f.addRow(check(P.get("caption_name", False), setp("caption_name"), _tr("Use the shooter's name as caption")))
            f.addRow(check(P.get("reloads", True), setp("reloads"), _tr("Show an R where a reload was marked")))
            f.addRow(check(P.get("guns", True), setp("guns"), _tr("Show the weapons under it, when they have been marked")))
        elif k == "splits_list":
            f.addRow(_tr("Rows"), ispin(P.get("rows", 10), 1, 30, setp("rows")))
        elif k == "stats_bar":
            slots = list(P.get("slots", ["shots_of_total", "shot_time", "split"]))
            while len(slots) < 4:
                slots.append("")
            P["slots"] = [s for s in slots if s]
            for i in range(4):
                cb = self._metric_combo(slots[i], allow_none=True)

                def on(_, i=i, cb=cb):
                    cur = list(P.get("slots", []))
                    while len(cur) < 4:
                        cur.append("")
                    cur[i] = cb.currentData()
                    P["slots"] = [s for s in cur if s]
                    self.changed()
                cb.currentIndexChanged.connect(on)
                f.addRow(_tr("Slot {0}", i + 1), cb)
            pc = self._metric_combo(P.get("pulse", "shot_time"), allow_none=True)
            pc.currentIndexChanged.connect(lambda _: (P.__setitem__("pulse", pc.currentData()), self.changed()))
            f.addRow(_tr("Grows + flashes on each shot"), pc)
        elif k == "metric":
            cb = self._metric_combo(P.get("metric", "hit_factor"))
            cb.currentIndexChanged.connect(lambda _: (P.__setitem__("metric", cb.currentData()), self.changed()))
            f.addRow(_tr("Metric"), cb)
            f.addRow(_tr("Label (empty = default)"), line(P.get("label", ""), setp("label")))
            f.addRow(check(P.get("final_only", not scoring.METRICS.get(P.get("metric", ""),
                                                                       scoring.METRICS["run_time"]).live),
                           setp("final_only"), _tr("Only show after the last shot")))
            f.addRow(_tr("Value size"), ispin(P.get("size", 54), 12, 160, setp("size")))
            f.addRow(_tr("Accent"), color_pick("accent", "shooter"))
        elif k == "hf_gauge":
            f.addRow(_tr("Style"), combo(list(GAUGE_STYLES.items()), P.get("style", "speedometer"), setp("style")))
            f.addRow(_tr("Shows"), combo(list(GAUGE_SHOWS.items()), P.get("shows", "average"), setp("shows")))
            f.addRow(_tr("Label"), line(P.get("label", ""), setp("label")))
            f.addRow(check(P.get("points", True), setp("points"), _tr("Show points so far (speedometer and ring)")))
            f.addRow(check(P.get("background", True), setp("background"), _tr("Background panel")))
            note = QLabel(_tr("<small><b>Average so far</b> is all points so far divided by all time so far.<br>"
                          "<b>Pace now</b> goes up at every hit, sinks while you move, and settles on your hit "
                          "factor after the last shot. The white mark is your hit factor.<br>Which shot hit what isn't known, so the "
                          "hits and penalties you entered are spread over the shots: an estimate on the way, and "
                          "exactly your hit factor at the last shot.<br>Shown once the stage has shots and hits, "
                          "in sports scored by hit factor.</small>"))
            note.setWordWrap(True)
            f.addRow(note)
        elif k == "guns":
            f.addRow(_tr("Label"), line(_vt(P.get("label", "WEAPONS")), setp("label")))
            f.addRow(check(P.get("shots", True), setp("shots"), _tr("Shots")))
            f.addRow(check(P.get("split", True), setp("split"), _tr("Average split")))
            f.addRow(check(P.get("hits", True), setp("hits"), _tr("Hits, after the last shot")))
            note = QLabel(_tr("<small>Say which weapon was used under Analysis (Ctrl+J), or by right-clicking a shot in the "
                              "main window. The box is shown once that has been done.</small>"))
            note.setWordWrap(True)
            f.addRow(note)
        elif k == "reload":
            f.addRow(_tr("Label"), line(_vt(P.get("label", "RELOAD")), setp("label")))
            f.addRow(_tr("Stays for (s, 0 = until the next)"), dspin(P.get("stay", 2.5), 0, 30, 0.5, setp("stay"), 1))
            f.addRow(check(P.get("count", True), setp("count"), _tr("Which reload it is, when there are several")))
            f.addRow(check(P.get("moving", True), setp("moving"), _tr("Say when it was done on the move")))
            f.addRow(check(P.get("background", True), setp("background"), _tr("Background panel")))
            note = QLabel(_tr("<small>Mark the reloads under Analysis (Ctrl+J). The time is from shot to shot.</small>"))
            note.setWordWrap(True)
            f.addRow(note)
        elif k.startswith("cmp_"):
            self._compare_props(f, k, P, setp, check, combo, line, ispin, dspin)
        elif k == "text":
            le = line(P.get("text", ""), setp("text"))
            le.setToolTip(_tr("Use {name}, {club}, {division}, {stage}, {hit_factor}, {run_time} … any metric key"))
            f.addRow(_tr("Text"), le)
            f.addRow(QLabel(_tr("<small>Placeholders: {name} {full_name} {club} {division} {classification} {stage} "
                            "{sport} {run_time} {hit_factor} {points} …</small>")))
            f.addRow(_tr("Size"), ispin(P.get("size", 28), 8, 200, setp("size")))
            f.addRow(_tr("Colour"), color_pick("color", "text"))
            f.addRow(check(P.get("bold", True), setp("bold"), _tr("Bold")))
            f.addRow(check(P.get("background", False), setp("background"), _tr("Background panel")))
            f.addRow(_tr("Background colour"), color_pick("bg", "panel"))
        elif k == "logo":
            cb = self._image_combo(P.get("source", "club_logo"))
            cb.currentIndexChanged.connect(lambda _: (P.__setitem__("source", cb.currentData()), self.changed()))
            f.addRow(_tr("Image"), cb)
            f.addRow(_tr("Height"), ispin(P.get("height", 90), 10, 600, setp("height")))
            f.addRow(_tr("Opacity"), dspin(P.get("opacity", 1.0), 0.05, 1, 0.05, setp("opacity"), 2))
            f.addRow(check(P.get("background", False), setp("background"), _tr("Background panel")))
        elif k == "sponsors":
            f.addRow(_tr("Which logos"), combo([("shooter", _tr("The shooter's sponsors")), ("chosen", _tr("Chosen below"))],
                                          P.get("source", "shooter"), setp("source")))
            lst = QListWidget()
            ids = set(P.get("ids", []))
            for a in self.pr.assets.values():
                it = QListWidgetItem(thumb(a), a.name)
                it.setData(Qt.UserRole, a.id)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if a.id in ids else Qt.Unchecked)
                lst.addItem(it)

            def ids_changed(_):
                P["ids"] = [lst.item(i).data(Qt.UserRole) for i in range(lst.count())
                            if lst.item(i).checkState() == Qt.Checked]
                self.changed()
            lst.itemChanged.connect(ids_changed)
            lst.setMaximumHeight(120)
            f.addRow(_tr("Chosen logos"), lst)
            f.addRow(_tr("Layout"), combo([("column", _tr("Column")), ("row", _tr("Row"))], P.get("layout", "column"),
                                     setp("layout")))
            f.addRow(_tr("Logo height"), ispin(P.get("height", 70), 10, 400, setp("height")))
            f.addRow(_tr("Title"), line(_vt(P.get("title", "SPONSORS")), setp("title")))
            f.addRow(_tr("Rotate every (s, 0 = show all)"), dspin(P.get("cycle", 0), 0, 60, 0.5, setp("cycle"), 1))
            f.addRow(check(P.get("background", True), setp("background"), _tr("Background panel")))
        elif k == "shape":
            f.addRow(_tr("Name"), line(_tr(P.get("name", "bar")), setp("name")))
            self._geo["w"] = dspin(P.get("w", 0.3), 0.005, 1, 0.005, setp("w"))
            self._geo["h"] = dspin(P.get("h", 0.07), 0.002, 1, 0.005, setp("h"))
            f.addRow(_tr("Width (part of screen)"), self._geo["w"])
            f.addRow(_tr("Height (part of screen)"), self._geo["h"])
            f.addRow(_tr("Fill"), color_pick("fill", "panel"))
            f.addRow(_tr("Opacity"), dspin(P.get("opacity", 0.88), 0.0, 1, 0.05, setp("opacity"), 2))
            f.addRow(_tr("Shape"), combo([("", _tr("Theme default"))] + list(SHAPES.items()), P.get("style", ""),
                                    setp("style")))
            f.addRow(check(P.get("underline") == "shooter",
                           lambda v: P.__setitem__("underline", "shooter" if v else ""), _tr("Shooter-colour underline")))
            f.addRow(check(P.get("stripes", False), setp("stripes"), _tr("Warning stripes")))
            f.addRow(check(P.get("brackets", True), setp("brackets"), _tr("Corner brackets")))
        lay.addWidget(box)
        box.show()

    def _rows_pick(self, P):
        now = list(P.get("rows") or [])
        lst = QListWidget()
        lst.setDragDropMode(QAbstractItemView.InternalMove)
        lst.setMinimumHeight(150)
        for key in now + [q for q in scoring.METRICS if q not in now]:
            m = scoring.METRICS.get(key)
            if m is None or key not in now and (m.live or not scoring.suits(key, self.pr.sport, self.theme.end.target)):
                continue
            it = QListWidgetItem(_tr(m.label))
            it.setData(Qt.UserRole, key)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Checked if key in now else Qt.Unchecked)
            lst.addItem(it)

        def on(*_):
            P["rows"] = [lst.item(i).data(Qt.UserRole) for i in range(lst.count()) if lst.item(i).checkState() == Qt.Checked]
            self.changed()
        lst.itemChanged.connect(on)
        lst.model().rowsMoved.connect(on)
        return lst

    def _compare_props(self, f, k, P, setp, check, combo, line, ispin, dspin):
        def several(title, items, key, standard):
            """A tick for each thing to show. The order is the order they are listed in."""
            f.addRow(QLabel(f"<b>{title}</b>"))
            now = list(P.get(key, standard))
            for q, name in items:
                def on(v, q=q):
                    cur = set(P.get(key, standard))
                    (cur.add if v else cur.discard)(q)
                    P[key] = [i for i, _ in items if i in cur]
                f.addRow(check(q in now, on, name))

        if k != "cmp_lead":
            ready = next(e for e in comparison_elements() if e.kind == k)
            self._geo["w"] = dspin(P.get("w", ready.params["w"]), 0.05, 1, 0.01, setp("w"))
            f.addRow(_tr("Width (part of screen)"), self._geo["w"])
        if k == "cmp_lead":
            f.addRow(_tr("Label (empty = none)"), line(_vt(P.get("label", "LEADS NOW")), setp("label")))
            f.addRow(_tr("Line below (empty = none)"), line(_vt(P.get("sub", "at the same place on the stage")), setp("sub")))
            f.addRow(check(P.get("name", True), setp("name"), _tr("Show the shooter's name")))
            f.addRow(_tr("Decimals"), ispin(P.get("decimals", 2), 1, 3, setp("decimals")))
        elif k == "cmp_parts":
            f.addRow(_tr("Title"), line(_vt(P.get("title", "WHERE THE TIME GOES")), setp("title")))
            several(_tr("Parts of the stage"), [("start", _tr("The start")), ("move", _tr("Moving between positions")),
                                           ("place", _tr("Each position"))], "show", ["start", "move", "place"])
            several(_tr("Under each position"), [(k, _tr(q)) for k, q in compare.FIELDS.items()], "fields", PART_FIELDS)
            f.addRow(QLabel(_tr("<b>Also</b>")))
            f.addRow(check(P.get("gain", True), setp("gain"), _tr("What the first shooter gains")))
            f.addRow(_tr("Heading for the gain"), line(_vt(P.get("gain_label", "GAIN")), setp("gain_label")))
            f.addRow(check(P.get("total", True), setp("total"), _tr("The total at the bottom")))
        elif k == "cmp_fields":
            f.addRow(_tr("Title"), line(_vt(P.get("title", "SIDE BY SIDE")), setp("title")))
            f.addRow(check(P.get("mark", True), setp("mark"), _tr("Mark the better figure in green")))
            slots = [q for q in P.get("slots", CMP_FIELDS) if q]
            for i in range(12):
                cb = QComboBox()
                cb.addItem(_tr("(empty)"), "")
                for key, name in compare.WHOLE.items():
                    cb.addItem(_tr(name), key)
                cb.insertSeparator(cb.count())
                for m in scoring.metrics_for(self.pr.sport):
                    cb.addItem(f"{sentence(_tr(m.label), app_language())}  ({_tr(m.group)})", m.key)
                cb.setCurrentIndex(max(0, cb.findData(slots[i] if i < len(slots) else "")))

                def on(_, i=i, cb=cb):
                    cur = [q for q in P.get("slots", CMP_FIELDS) if q]
                    if i < len(cur):
                        cur[i] = cb.currentData()
                    else:
                        cur.append(cb.currentData())
                    P["slots"] = [q for q in cur if q]
                    self.changed()
                    QTimer.singleShot(0, self._build_props)       # the lines below move up or down
                cb.currentIndexChanged.connect(on)
                f.addRow(_tr("Line {0}", i + 1), cb)
                if i >= len(slots):                              # one empty line to add the next in
                    break
        elif k == "cmp_curve":
            self._geo["h"] = dspin(P.get("h", 0.20), 0.05, 1, 0.01, setp("h"))
            f.addRow(_tr("Height (part of screen)"), self._geo["h"])
            f.addRow(_tr("Title (empty = none)"), line(_vt(P.get("title", "LEAD THROUGH THE STAGE")), setp("title")))
            f.addRow(check(P.get("parts", True), setp("parts"), _tr("Lines where one part ends")))
        elif k == "cmp_shots":
            f.addRow(_tr("Each shot shows"), combo([("splits", _tr("The time before it")), ("dots", _tr("A dot")), ("none", _tr("Nothing, just the count"))],
                                              P.get("boxes", "splits"), setp("boxes")))
            f.addRow(_tr("Positions"), combo([("all", _tr("All")), ("current", _tr("Only the one they are in"))], P.get("rows", "all"),
                                        setp("rows")))
            f.addRow(check(P.get("needed", True), setp("needed"), _tr("Shots needed, and extra shots")))
            f.addRow(check(P.get("kinds", True), setp("kinds"), _tr("What each shot was, if marked under Analysis")))
        f.addRow(check(P.get("background", True), setp("background"), _tr("Background panel")))
        note = QLabel("<small>" + (
            _tr("Positions, shots needed and what each shot was are set under Analysis (Ctrl+J).") if k == "cmp_shots" else
            _tr("Needs a beep for both shooters, and either a trace from above or shots for both. More is set under Analysis (Ctrl+J)."))
            + "</small>")
        note.setWordWrap(True)
        f.addRow(note)

    # ------------------------------------------------------------------ style tab
    def _style_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox(_tr("Shapes and type"))
        f = QFormLayout(g)
        self.shape_cb = QComboBox()
        for k, lab in SHAPES.items():
            self.shape_cb.addItem(lab, k)
        self.shape_cb.currentIndexChanged.connect(lambda _: self._set("shape", self.shape_cb.currentData()))
        f.addRow(_tr("Panel shape"), self.shape_cb)
        self.corner = QDoubleSpinBox()
        self.corner.setRange(0, 3)
        self.corner.setSingleStep(0.1)
        self.corner.valueChanged.connect(lambda v: self._set("corner", v))
        f.addRow(_tr("Corner size"), self.corner)
        self.cb_brackets = QCheckBox(_tr("Corner brackets"))
        self.cb_brackets.toggled.connect(lambda v: self._set("brackets", v))
        self.cb_hazard = QCheckBox(_tr("Warning stripes"))
        self.cb_hazard.toggled.connect(lambda v: self._set("hazard", v))
        self.cb_border = QCheckBox(_tr("Thin border on panels"))
        self.cb_border.toggled.connect(lambda v: self._set("border", v))
        for c in (self.cb_brackets, self.cb_hazard, self.cb_border):
            f.addRow(c)
        row = QHBoxLayout()
        self.cb_bundled = QCheckBox(_tr("Built-in font (Barlow Condensed)"))
        self.font_cb = QFontComboBox()
        self.cb_bundled.toggled.connect(self._font_changed)
        self.font_cb.currentFontChanged.connect(lambda _: self._font_changed())
        row.addWidget(self.cb_bundled)
        row.addWidget(self.font_cb, 1)
        f.addRow(_tr("Font"), row)
        self.cb_italic = QCheckBox(_tr("Italic"))
        self.cb_italic.toggled.connect(lambda v: self._set("italic", v))
        f.addRow(self.cb_italic)
        self.gscale = QDoubleSpinBox()
        self.gscale.setRange(0.4, 2.5)
        self.gscale.setSingleStep(0.05)
        self.gscale.valueChanged.connect(lambda v: self._set("scale", v))
        f.addRow(_tr("Overall size"), self.gscale)
        v.addWidget(g)
        g = QGroupBox(_tr("Colours"))
        grid = QGridLayout(g)
        self.color_btns = {}
        for i, (key, lab) in enumerate(COLOR_LABELS.items()):
            b = ColorButton(self.theme.color(key))
            b.changed.connect(lambda val, key=key: (self.theme.colors.__setitem__(key, val), self.changed()))
            self.color_btns[key] = b
            grid.addWidget(QLabel(lab), i // 2, (i % 2) * 2)
            grid.addWidget(b, i // 2, (i % 2) * 2 + 1)
        v.addWidget(g)
        g = QGroupBox(_tr("Movement trace"))
        f = QFormLayout(g)
        self.tr_w = QDoubleSpinBox()
        self.tr_w.setRange(0.2, 4)
        self.tr_w.setSingleStep(0.1)
        self.tr_w.valueChanged.connect(lambda v: (self.theme.trace.__setitem__("width", v), self.changed()))
        f.addRow(_tr("Line width"), self.tr_w)
        self.tr_checks = {}
        for key, lab in (("markers", _tr("Mark every shot on the line")), ("beads", _tr("Dots every 0.5 s")),
                         ("stops", _tr("Rings where the shooter stopped")),
                         ("label", _tr("Name tag on the shooter"))):
            c = QCheckBox(lab)
            c.toggled.connect(lambda val, key=key: (self.theme.trace.__setitem__(key, val), self.changed()))
            self.tr_checks[key] = c
            f.addRow(c)
        self.tr_marks = QComboBox()
        self.tr_marks.addItem(_tr("Dots, with a ring as each is fired"), "dots")
        self.tr_marks.addItem(_tr("Numbered squares"), "numbers")
        self.tr_marks.currentIndexChanged.connect(
            lambda _: (self.theme.trace.__setitem__("marker_style", self.tr_marks.currentData()), self.changed()))
        f.addRow(_tr("Shot marks"), self.tr_marks)
        self.tr_side = QComboBox()
        for k, lab in (("auto", _tr("Auto (above; shooter 2 below)")), ("above", _tr("Above the shooter")),
                       ("below", _tr("Below the shooter")), ("left", _tr("Left of the shooter")), ("right", _tr("Right of the shooter"))):
            self.tr_side.addItem(lab, k)
        self.tr_side.setToolTip(_tr("The name sits beyond the shooter's outline so it never covers the shooter or the gun.\n"
                                "Pick the side away from where the gun points in your camera view."))
        self.tr_side.currentIndexChanged.connect(
            lambda _: (self.theme.trace.__setitem__("label_side", self.tr_side.currentData()), self.changed()))
        f.addRow(_tr("Name position"), self.tr_side)
        self.tr_gap = QSpinBox()
        self.tr_gap.setRange(0, 400)
        self.tr_gap.setSuffix(" %")
        self.tr_gap.setSingleStep(10)
        self.tr_gap.setToolTip(_tr("How far the name sits from the shooter, as a share of their size on screen.\n"
                               "Raise it if the tag covers the shooter or the gun; a thin leader line keeps\n"
                               "it clearly attached to them."))
        self.tr_gap.valueChanged.connect(
            lambda v: (self.theme.trace.__setitem__("label_gap", v), self.changed()))
        f.addRow(_tr("Name distance"), self.tr_gap)
        self.tr_when = QComboBox()
        from ..overlay import LABEL_WHEN
        for k, lab in LABEL_WHEN:
            self.tr_when.addItem(lab, k)
        self.tr_when.setToolTip(_tr("When the name tag is on screen"))
        self.tr_when.currentIndexChanged.connect(
            lambda _: (self.theme.trace.__setitem__("label_when", self.tr_when.currentData()), self.changed()))
        f.addRow(_tr("Name shown"), self.tr_when)
        self.tr_after = QSpinBox()
        self.tr_after.setRange(0, 100)
        self.tr_after.setSuffix(" %")
        self.tr_after.setToolTip(_tr("Tracking stops at the last shot. The path drawn so far stays on screen at\n"
                                 "this strength – 100 % leaves it as it was, 0 % removes it altogether."))
        self.tr_after.valueChanged.connect(
            lambda v: (self.theme.trace.__setitem__("after_last", v), self.changed()))
        f.addRow(_tr("Kept after the last shot"), self.tr_after)
        v.addWidget(g)
        v.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(w)
        return sc

    def _set(self, attr, val):
        if self._building:
            return
        setattr(self.theme, attr, val)
        self.changed()

    def _font_changed(self, *_):
        if self._building:
            return
        self.font_cb.setEnabled(not self.cb_bundled.isChecked())
        self.theme.font_family = "" if self.cb_bundled.isChecked() else self.font_cb.currentFont().family()
        self.changed()

    def _load_style(self):
        self._building = True
        t = self.theme
        self.shape_cb.setCurrentIndex(max(0, self.shape_cb.findData(t.shape)))
        self.corner.setValue(t.corner)
        self.cb_brackets.setChecked(t.brackets)
        self.cb_hazard.setChecked(t.hazard)
        self.cb_border.setChecked(t.border)
        self.cb_bundled.setChecked(not t.font_family)
        if t.font_family:
            from PySide6.QtGui import QFont
            self.font_cb.setCurrentFont(QFont(t.font_family))
        self.font_cb.setEnabled(bool(t.font_family))
        self.cb_italic.setChecked(t.italic)
        self.gscale.setValue(t.scale)
        for k, b in self.color_btns.items():
            b.set(t.color(k))
        self.tr_w.setValue(t.trace.get("width", 1.0))
        self.tr_marks.setCurrentIndex(max(0, self.tr_marks.findData(t.trace.get("marker_style", "dots"))))
        self.tr_side.setCurrentIndex(max(0, self.tr_side.findData(t.trace.get("label_side", "auto"))))
        self.tr_after.setValue(int(t.trace.get("after_last", 35)))
        self.tr_gap.setValue(int(t.trace.get("label_gap", 150)))
        self.tr_when.setCurrentIndex(max(0, self.tr_when.findData(t.trace.get("label_when", "always"))))
        for k, c in self.tr_checks.items():
            c.setChecked(t.trace.get(k, True))
        self._building = False

    # ------------------------------------------------------------------ assets tab
    def _assets_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel(_tr("Images in this project: logos, sponsor logos, custom targets")))
        self.asset_list = QListWidget()
        self.asset_list.setIconSize(QSize(80, 40))
        self.asset_list.currentItemChanged.connect(lambda *_: self._say_where())
        v.addWidget(self.asset_list, 1)
        self.where = QLabel()
        self.where.setWordWrap(True)
        v.addWidget(self.where)
        row = QHBoxLayout()
        for txt, fn in ((_tr("Add images…"), self.add_assets), (_tr("Rename…"), self.rename_asset),
                        (_tr("Remove"), self.remove_asset)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        how = QLabel(_tr("<small>An image isn't shown until it is used for something. Own logo and club logo: on the name plate and the "
                         "end screen. Sponsors: in the sponsor spots and on the end screen. To place one anywhere else, add <b>Logo / "
                         "image</b> under Elements.</small>"))
        how.setWordWrap(True)
        v.addWidget(how)
        self.assign_box = QGroupBox(_tr("Use for each shooter"))
        self.assign_layout = QVBoxLayout(self.assign_box)
        v.addWidget(self.assign_box, 2)
        return w

    def _fill_assets(self):
        self.asset_list.clear()
        for a in self.pr.assets.values():
            it = QListWidgetItem(thumb(a, 40), a.name)
            it.setData(Qt.UserRole, a.id)
            self.asset_list.addItem(it)
        lay = self.assign_layout
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        n = 2 if self.pr.mode == "sbs" else 1
        for i in range(n):
            sh = self.pr.tracks[i].shooter
            g = QGroupBox(sh.name())
            f = QFormLayout(g)
            for attr, lab in (("logo_id", _tr("Own / team logo")), ("club_logo_id", _tr("Club logo"))):
                cb = self._image_combo("asset:" + getattr(sh, attr) if getattr(sh, attr) else "", False)
                cb.currentIndexChanged.connect(
                    lambda _, cb=cb, sh=sh, attr=attr: (setattr(sh, attr, (cb.currentData() or "")[6:]),
                                                        self.changed()))
                f.addRow(lab, cb)
            lst = QListWidget()
            lst.setIconSize(QSize(60, 30))
            lst.setMaximumHeight(130)
            for a in self.pr.assets.values():
                it = QListWidgetItem(thumb(a, 30), a.name)
                it.setData(Qt.UserRole, a.id)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if a.id in sh.sponsor_ids else Qt.Unchecked)
                lst.addItem(it)

            def sp_changed(_, lst=lst, sh=sh):
                sh.sponsor_ids = [lst.item(k).data(Qt.UserRole) for k in range(lst.count())
                                  if lst.item(k).checkState() == Qt.Checked]
                self.changed()
            lst.itemChanged.connect(sp_changed)
            f.addRow(_tr("Sponsors"), lst)
            lay.addWidget(g)

    def _say_where(self):
        """Where the chosen image is to be seen."""
        a = self._sel_asset()
        self.where.setVisible(a is not None)
        if a is not None:
            got = shown_in(self.pr, self.theme, a.id)
            self.where.setText(_tr("<b>{0}</b> is shown: {1}.", html.escape(a.name), ", ".join(got)) if got else
                               _tr("<b>{0}</b> isn't shown anywhere yet.", html.escape(a.name)))

    def add_assets(self):
        files, _ = QFileDialog.getOpenFileNames(self, _tr("Add logos / images"), "", IMAGE_FILTER)
        for fpath in files:
            a = Asset.from_file(fpath)
            if QImage.fromData(a.bytes()).isNull():
                QMessageBox.warning(self, _tr("Image"), _tr("Couldn't read {0} as an image.", os.path.basename(fpath)))
                continue
            self.pr.assets[a.id] = a
        self._fill_assets()
        self._build_props()
        self._load_end()
        self.changed()

    def _sel_asset(self):
        it = self.asset_list.currentItem()
        return self.pr.assets.get(it.data(Qt.UserRole)) if it else None

    def rename_asset(self):
        a = self._sel_asset()
        if a:
            name, ok = QInputDialog.getText(self, _tr("Rename"), _tr("Name"), text=a.name)
            if ok and name:
                a.name = name
                self._fill_assets()

    def remove_asset(self):
        a = self._sel_asset()
        if not a:
            return
        del self.pr.assets[a.id]
        for t in self.pr.tracks:
            sh = t.shooter
            if sh.logo_id == a.id:
                sh.logo_id = ""
            if sh.club_logo_id == a.id:
                sh.club_logo_id = ""
            sh.sponsor_ids = [i for i in sh.sponsor_ids if i != a.id]
        self._fill_assets()
        self._build_props()
        self.changed()

    # ------------------------------------------------------------------ end screen tab
    def _end_tab(self):
        w = QWidget()
        f = QFormLayout(w)
        self.end_mode = QComboBox()
        for k, lab in END_MODES.items():
            self.end_mode.addItem(lab, k)
        self.end_mode.currentIndexChanged.connect(self._end_mode_chosen)
        f.addRow(_tr("End with"), self.end_mode)
        self.end_how = QLabel()
        self.end_how.setWordWrap(True)
        f.addRow(self.end_how)
        self.end_anew = QPushButton(_tr("Start over from the result card"))
        self.end_anew.clicked.connect(self._take_apart)
        f.addRow(self.end_anew)
        self.end_holes = QCheckBox(_tr("Animate the target: shoot the hits into it one by one"))
        self.end_holes.toggled.connect(self._end_changed)
        f.addRow(self.end_holes)
        self.target_cb = QComboBox()
        for k, lab in TARGETS.items():
            self.target_cb.addItem(lab, k)
        self.target_cb.currentIndexChanged.connect(self._end_changed)
        f.addRow(_tr("Target"), self.target_cb)
        self.custom_target_cb = QComboBox()
        self.custom_target_cb.currentIndexChanged.connect(self._end_changed)
        f.addRow(_tr("Custom target image"), self.custom_target_cb)
        self.end_title = QLineEdit()
        self.end_title.setPlaceholderText(_tr("(stage name)"))
        self.end_title.textChanged.connect(self._end_changed)
        f.addRow(_tr("Title"), self.end_title)
        self.end_bg = QComboBox()
        for k, lab in (("grid", _tr("Blurred video + grid")), ("blur", _tr("Blurred video")), ("solid", _tr("Solid colour")),
                       ("video", _tr("The video as it is")), ("image", _tr("A picture of your own"))):
            self.end_bg.addItem(lab, k)
        self.end_bg.currentIndexChanged.connect(self._end_changed)
        f.addRow(_tr("Background"), self.end_bg)
        row = QHBoxLayout()
        self.end_img, self.end_fit, pick = QComboBox(), QComboBox(), QPushButton(_tr("Choose…"))
        for k, lab in FITS.items():
            self.end_fit.addItem(lab, k)
        for c in (self.end_img, self.end_fit):
            c.currentIndexChanged.connect(self._end_changed)
        pick.clicked.connect(self._pick_end_image)
        for c in (self.end_img, pick, self.end_fit):
            row.addWidget(c)
        self.end_img_row = QWidget()
        self.end_img_row.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        f.addRow(_tr("Picture"), self.end_img_row)
        self.end_logo = QCheckBox(_tr("Show shooter and club logos"))
        self.end_logo.toggled.connect(self._end_changed)
        self.end_spons = QCheckBox(_tr("Show the shooter's sponsors"))
        self.end_spons.toggled.connect(self._end_changed)
        f.addRow(self.end_logo)
        f.addRow(self.end_spons)
        self.stat_cbs = []
        f.addRow(QLabel(_tr("<b>Four big numbers</b> (empty = chosen by sport)")))
        for i in range(4):
            cb = self._metric_combo("", allow_auto=True)
            cb.currentIndexChanged.connect(self._end_changed)
            self.stat_cbs.append(cb)
            f.addRow(_tr("Box {0}", i + 1), cb)
        f.addRow(QLabel(_tr("<b>Breakdown rows</b> – tick and drag to order (none ticked = chosen by sport)")))
        self.rows_list = QListWidget()
        self.rows_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.rows_list.itemChanged.connect(self._end_changed)
        self.rows_list.model().rowsMoved.connect(self._end_changed)
        f.addRow(self.rows_list)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(w)
        return sc

    def _load_end(self):
        self._building = True
        e = self.theme.end
        self.end_mode.setCurrentIndex(max(0, self.end_mode.findData(e.mode)))
        self.end_holes.setChecked(self.pr.export.holes)
        self.end_img.clear()
        self.end_img.addItem(_tr("(none)"), "")
        for a in self.pr.assets.values():
            self.end_img.addItem(thumb(a), a.name, a.id)
        self.end_img.setCurrentIndex(max(0, self.end_img.findData(e.image)))
        self.end_fit.setCurrentIndex(max(0, self.end_fit.findData(e.image_fit)))
        self._end_enabled()
        self.target_cb.setCurrentIndex(max(0, self.target_cb.findData(e.target)))
        self.custom_target_cb.clear()
        self.custom_target_cb.addItem(_tr("(choose an image under Logos & sponsors)"), "")
        for a in self.pr.assets.values():
            self.custom_target_cb.addItem(thumb(a), a.name, a.id)
        self.custom_target_cb.setCurrentIndex(max(0, self.custom_target_cb.findData(e.custom_target)))
        self.custom_target_cb.setEnabled(e.target == "custom")
        self.end_title.setText(e.title)
        self.end_bg.setCurrentIndex(max(0, self.end_bg.findData(e.background)))
        self.end_logo.setChecked(e.show_logo)
        self.end_spons.setChecked(e.show_sponsors)
        for i, cb in enumerate(self.stat_cbs):
            now = e.stats[i] if i < len(e.stats) else ""
            cb.clear()                                  # what there is to choose goes by the target
            fresh = self._metric_combo(now, allow_auto=True)
            for n in range(fresh.count()):
                cb.addItem(fresh.itemText(n), fresh.itemData(n))
            cb.setCurrentIndex(max(0, cb.findData(now)))
        self.rows_list.clear()
        order = list(e.rows) + [k for k in scoring.METRICS if k not in e.rows]
        for k in order:
            m = scoring.METRICS[k]
            if m.live or k not in e.rows and not scoring.suits(k, self.pr.sport, e.target):
                continue
            it = QListWidgetItem(f"{_tr(m.label)}   ({_tr(m.group)})")
            it.setData(Qt.UserRole, k)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Checked if k in e.rows else Qt.Unchecked)
            self.rows_list.addItem(it)
        self._building = False

    def _end_enabled(self):
        """Only what the chosen kind of ending goes by can be changed."""
        e = self.theme.end
        card, free, on = e.mode == "card", e.mode == "free", e.mode != "none"
        for w in (self.end_title, self.rows_list, *self.stat_cbs):
            w.setEnabled(card)
        for w in (self.target_cb, self.end_logo, self.end_spons, self.end_holes):
            w.setEnabled(card or free)
        self.end_bg.setEnabled(card or free)
        self.end_img_row.setEnabled(on and (e.mode == "image" or e.background == "image"))
        self.end_anew.setVisible(free)
        self.end_how.setText({
            "free": _tr("Everything on the card is a piece of its own now. Drag them in the picture, resize them with the mouse wheel, "
                        "and take away or add more under <b>Elements</b>."),
            "image": _tr("Choose the picture below. Nothing is written on it."),
            "none": _tr("The clip ends with the run."), "card": ""}[e.mode])
        self.end_how.setVisible(e.mode != "card")

    def _end_mode_chosen(self, *_):
        if self._building:
            return
        e = self.theme.end
        e.mode = self.end_mode.currentData()
        if e.mode == "free" and not e.elements:
            self._take_apart()
        self.sel = ""
        if not self.show_end.isChecked():
            self.show_end.setChecked(True)
        self._end_enabled()
        self._fill_element_list()
        self.preview.request()

    def _take_apart(self, *_):
        comp = Composer(self.pr, self.infos)
        two = self.pr.mode == "sbs"
        self.theme.end.elements = end_elements(self.theme, self.pr.sport, [t.shooter for t in comp.tracks()],
                                               comp.regions(comp.W, comp.H, 1.0)[0], two)
        self.sel = ""
        self._fill_element_list()
        self.preview.request()

    def _pick_end_image(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Picture for the result screen"), "", IMAGE_FILTER)
        if not f:
            return
        a = Asset.from_file(f)
        if QImage.fromData(a.bytes()).isNull():
            QMessageBox.warning(self, _tr("Image"), _tr("Couldn't read {0} as an image.", os.path.basename(f)))
            return
        self.pr.assets[a.id] = a
        self.theme.end.image = a.id
        self._fill_assets()
        self._load_end()
        self.changed()

    def _end_changed(self, *_):
        if self._building:
            return
        e = self.theme.end
        before, e.target = e.target, self.target_cb.currentData()
        self.custom_target_cb.setEnabled(e.target == "custom")
        e.custom_target = self.custom_target_cb.currentData() or ""
        e.title = self.end_title.text()
        e.background = self.end_bg.currentData()
        e.image, e.image_fit = self.end_img.currentData() or "", self.end_fit.currentData()
        self.pr.export.holes = self.end_holes.isChecked()
        self._end_enabled()
        e.show_logo = self.end_logo.isChecked()
        e.show_sponsors = self.end_spons.isChecked()
        stats = [cb.currentData() for cb in self.stat_cbs]
        e.stats = stats if all(stats) else []
        e.rows = [self.rows_list.item(i).data(Qt.UserRole) for i in range(self.rows_list.count())
                  if self.rows_list.item(i).checkState() == Qt.Checked]
        if not self.show_end.isChecked():
            self.show_end.setChecked(True)
        if e.target != before:
            self._load_end()
            self._build_props()
        self.preview.request()

    # ------------------------------------------------------------------ presets
    def _all(self):
        self.sets[self.cur] = self.pr.theme
        return self.sets[""], {k: t for k, t in self.sets.items() if k}

    def save_theme(self):
        name, ok = QInputDialog.getText(self, _tr("Export overlay"), _tr("Name"), text=self.theme.name or _tr("My overlay"))
        if not ok or not name:
            return
        base, own = self._all()
        base.name = name
        safe = overlays.folder_name(name, "") or "overlay"
        path, _ = QFileDialog.getSaveFileName(self, _tr("Export overlay"), str(themes_dir() / f"{safe}.ipsctheme.json"),
                                              _tr("Overlay (*.json)"))
        if not path:
            return
        self.write(path, overlays.dumps(base, self.pr.assets, own))

    def write(self, path, text) -> bool:
        try:
            overlays.save(path, text)
            return True
        except OSError as e:
            applog.quiet("an overlay couldn't be written", major=True)
            QMessageBox.critical(self, _tr("Export overlay"), _tr("Couldn't write the file:\n{0}", e))
            return False

    def _shooter(self):
        sh = self.pr.tracks[0].shooter
        return sh.first_name, sh.last_name

    def load_theme(self):
        d = overlays.folder(*self._shooter())
        path, _ = QFileDialog.getOpenFileName(self, _tr("Import overlay"), str(d if overlays.files(d) else themes_dir()),
                                              _tr("Overlays and pictures (*.json *.png *.webp *.svg *.jpg *.jpeg);;All files (*)"))
        if path:
            self.read(path)

    def read(self, path: str) -> bool:
        if path.lower().endswith(overlays.PICTURES):
            return self.use_design(path)
        try:
            with open(path, encoding="utf8") as fh:
                b = overlays.loads(fh.read())
        except Exception as e:  # noqa: BLE001
            applog.quiet("an overlay couldn't be read", major=True)
            QMessageBox.critical(self, _tr("Import overlay"), _tr("Couldn't read the overlay:\n{0}", e))
            return False
        for k, a in b.assets.items():
            self.pr.assets.setdefault(k, a)
        # one for a single format goes in there; the rest is for all of them
        key = b.preset or ("instagram" if b.theme.canvas else "")
        if key:
            self.sets[key] = b.theme
            self.sets.update({k: t for k, t in b.presets.items() if k != key})
        else:
            self.sets = {"": b.theme, **{k: t for k, t in self.sets.items() if k}, **b.presets}
        self.pr.overlay_file = "" if not key else self.pr.overlay_file
        self.cur = key
        self.pr.theme = self.sets[key]
        self.show_format(key)
        return True

    def keep(self, *_):
        """Into the shooter's folder, for the format that is shown."""
        d = overlays.folder(*self._shooter(), make=True)
        if d is None:
            QMessageBox.information(self, _tr("Keep for the shooter"), _tr("The shooter has no name yet. Fill it in under Stage setup."))
            return
        self._all()
        path = overlays.file_for(d, self.cur)
        if path.exists() and QMessageBox.question(self, _tr("Keep for the shooter"),
                                                  _tr("Replace the one that is there for this format?")) != QMessageBox.Yes:
            return
        if self.write(path, overlays.dumps(self.theme, self.pr.assets, preset=self.cur)):
            if not self.cur:
                self.pr.overlay_file = path.name
            QMessageBox.information(self, _tr("Keep for the shooter"),
                                    _tr("Kept for {0}. New stages use it by themselves.", " ".join(self._shooter()).strip()) if not self.cur
                                    else _tr("Kept for {0}. It is used by itself when you export with {1}.",
                                             " ".join(self._shooter()).strip(), outputs.by_key(self.cur).name))

    def open_folder(self, *_):
        d = overlays.folder(*self._shooter(), make=True)
        if d is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def reset_theme(self):
        if QMessageBox.question(self, _tr("Reset"), _tr("Go back to the default overlay?")) == QMessageBox.Yes:
            self.pr.theme = overlays.for_shape(default_theme(), self.theme.canvas) if self.theme.canvas else default_theme()
            self.sel = ""
            self.refresh_all()
