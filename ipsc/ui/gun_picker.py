"""Choosing a weapon, and the list of the user's own ones."""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from .. import guns, settings
from ..i18n import tr as _tr

ICON = QSize(60, 16)


def own() -> list:
    return list(dict.fromkeys(guns.clean(*g) for g in settings.get().own_guns if len(g) == 2 and str(g[1]).strip()))


def choices(tracks=()) -> list:
    """The ready-made ones, the user's own, and those already used on this stage."""
    there = [g for t in tracks for g in guns.used(t)]
    return list(dict.fromkeys([(s, "") for s in guns.SHAPES] + own() + there))


class OwnGuns(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Own weapons"))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        say = QLabel(_tr("Weapons you add here can be chosen on every stage. The name is shown on the video as you write it."))
        say.setWordWrap(True)
        v.addWidget(say)
        self.list = QListWidget()
        self.list.setIconSize(ICON)
        self.list.itemSelectionChanged.connect(lambda: self.b_remove.setEnabled(bool(self.list.selectedItems())))
        v.addWidget(self.list)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.name.setPlaceholderText(_tr("Name of the weapon"))
        self.name.textChanged.connect(lambda t: self.b_add.setEnabled(bool(t.strip())))
        self.shape = QComboBox()
        self.shape.setIconSize(ICON)
        for s, n in guns.SHAPES.items():
            self.shape.addItem(guns.icon(s), _tr(n), s)
        self.shape.setToolTip(_tr("The silhouette it is shown with"))
        self.b_add = QPushButton(_tr("Add"))
        self.b_add.setEnabled(False)
        self.b_add.clicked.connect(self.add)
        self.name.returnPressed.connect(self.add)
        row.addWidget(self.name, 1)
        row.addWidget(self.shape)
        row.addWidget(self.b_add)
        v.addLayout(row)
        self.b_remove = QPushButton(_tr("Remove from the list"))
        self.b_remove.setEnabled(False)
        self.b_remove.setToolTip(_tr("Stages where it is used keep it"))
        self.b_remove.clicked.connect(self.remove)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.reject)
        for b in (self.b_add, self.b_remove, box.button(QDialogButtonBox.Close)):
            b.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.b_remove)
        row.addStretch(1)
        row.addWidget(box)
        v.addLayout(row)
        self.added = None
        self._fill()

    def _fill(self):
        self.list.clear()
        for g in own():
            QListWidgetItem(guns.icon(g[0]), g[1], self.list)

    def _keep(self, rows):
        s = settings.get()
        s.own_guns = [list(g) for g in rows]
        s.save()
        self._fill()

    def add(self):
        if self.name.text().strip():
            self.added = guns.clean(self.shape.currentData(), self.name.text())
            self._keep([g for g in own() if g != self.added] + [self.added])
            self.name.clear()

    def remove(self):
        i = self.list.currentRow()
        if i >= 0:
            rows = own()
            if rows.pop(i) == self.added:
                self.added = None
            self._keep(rows)
