"""IPSC Shot Analyzer – desktop entry point."""
import os
import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from ipsc.ui.main_window import MainWindow


def dark_palette(app: QApplication):
    app.setStyle("Fusion")
    p = QPalette()
    base, alt, text = QColor(32, 34, 40), QColor(44, 47, 55), QColor(225, 228, 235)
    for role, c in [(QPalette.Window, base), (QPalette.WindowText, text), (QPalette.Base, QColor(24, 26, 31)),
                    (QPalette.AlternateBase, alt), (QPalette.ToolTipBase, alt), (QPalette.ToolTipText, text),
                    (QPalette.Text, text), (QPalette.Button, alt), (QPalette.ButtonText, text),
                    (QPalette.Highlight, QColor(0, 170, 200)), (QPalette.HighlightedText, QColor(0, 0, 0))]:
        p.setColor(role, c)
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(110, 110, 120))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(110, 110, 120))
    app.setPalette(p)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("IPSC Shot Analyzer")
    dark_palette(app)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) and sys.argv[1].endswith(".json"):
        from ipsc.models import Project
        with open(sys.argv[1], encoding="utf8") as fh:
            w.project_path = sys.argv[1]
            w.load_project(Project.from_json(fh.read()), analyze=False)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
