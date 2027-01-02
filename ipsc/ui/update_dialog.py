"""Tells about a newer version, and closes the app when this one may no longer be used."""
from __future__ import annotations

import threading

from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout

from .. import __version__, applog, updates
from ..i18n import tr as _tr


class Ask(QObject):
    """Does something slow on the side and hands over the answer in the window's own thread."""
    done = Signal(object, object)               # answer, or what went wrong

    def __init__(self, what, parent=None):
        super().__init__(parent)
        self.what = what

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def _run(self):
        try:
            got = (self.what(), None)
        except Exception as e:  # noqa: BLE001 - offline, blocked, out of requests: all the same here
            got = (None, e)
        try:
            self.done.emit(*got)
        except RuntimeError:                    # the window is gone
            pass


class UpdateDialog(QDialog):
    def __init__(self, news: updates.News, parent=None):
        super().__init__(parent)
        self.news, self.must = news, news.required is not None
        self.setWindowTitle(_tr("Update needed") if self.must else _tr("New version"))
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        new = updates.name(news.latest.version)
        head = QLabel(_tr("<h3>This version can no longer be used</h3>") if self.must else
                      _tr("<h3>Version {0} is available</h3>", new))
        say = QLabel(_tr("You have {0}. Install version {1} to go on using the app. Your stages, settings and training log "
                         "are kept.", __version__, new) if self.must else
                     _tr("You have {0}. Your stages, settings and training log are kept when you update.", __version__))
        say.setWordWrap(True)
        v.addWidget(head)
        v.addWidget(say)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setMinimumHeight(320)
        self.text.hide()
        v.addWidget(self.text)
        row = QHBoxLayout()
        self.b_page = QPushButton(_tr("Open the download page"))
        self.b_page.clicked.connect(self.open_page)
        self.b_news = QPushButton(_tr("See what's new"))
        self.b_news.clicked.connect(self.show_news)
        self.b_no = QPushButton(_tr("Quit") if self.must else _tr("Ignore this version"))
        self.b_no.setToolTip("" if self.must else _tr("You won't be told again until there is a newer one"))
        self.b_no.clicked.connect(self.no)
        for b in (self.b_page, self.b_news):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.b_no)
        v.addLayout(row)
        self.b_page.setDefault(True)

    def open_page(self):
        QDesktopServices.openUrl(QUrl(self.news.latest.page))
        if not self.must:
            self.accept()

    def show_news(self):
        self.b_news.setEnabled(False)
        self.text.setPlainText(_tr("Fetching…"))
        self.text.show()
        self.adjustSize()
        self._ask = Ask(lambda: updates.changelog(self.news), self)
        self._ask.done.connect(lambda text, e: self.text.setMarkdown(text) if text else
                               self.text.setPlainText(_tr("Couldn't fetch it. It is on the download page too.")))
        self._ask.start()

    def no(self):
        if not self.must:
            updates.ignore(self.news.latest.version)
        self.reject()


def may_start(before_telling=None) -> bool:
    """Before the window opens. False: this version is closed, and the user has been told.

    before_telling: called when the message is about to show, to get the loading screen out of its way."""
    news = updates.closed()
    if news is None:
        return True
    got, loop = [], QEventLoop()                # it may have been opened again since
    ask = Ask(updates.look)
    ask.done.connect(lambda n, e: (got.append(n), loop.quit()))
    QTimer.singleShot(int(updates.TIMEOUT * 1000) + 1000, loop.quit)
    ask.start()
    loop.exec()
    if got and got[0] is not None:
        news = got[0]
        if news.required is None:
            return True
    if before_telling:
        before_telling()
    UpdateDialog(news).exec()
    return False


class Checker(QObject):
    """Asks once when the app has started, and when the user wants to know."""

    def __init__(self, window):
        super().__init__(window)
        self.w, self.ask, self.told = window, None, False

    def start(self, asked: bool = False):
        if self.ask is not None:
            return
        self.ask = Ask(updates.look, self)
        self.ask.done.connect(lambda news, e: self._got(news, e, asked))
        self.ask.start()

    def _got(self, news, error, asked):
        self.ask = None
        if error is not None:
            # offline at a range is no fault, so what wasn't asked for is only in verbose
            (applog.warn if asked else applog.step)(f"couldn't look for a new version: {type(error).__name__}: {error}")
            if asked:
                QMessageBox.information(self.w, _tr("New version"), _tr("Couldn't reach GitHub. Check your internet connection."))
            return
        if news.required is not None:
            return self._stop(news)
        if news.latest is None:
            if asked:
                QMessageBox.information(self.w, _tr("New version"), _tr("You have the latest version, {0}.", __version__))
            return
        if asked or not updates.ignored(news.latest.version):
            self._wait(lambda: UpdateDialog(news, self.w).exec())

    def _wait(self, then):
        """Not on top of another question the user is in the middle of."""
        if QApplication.activeModalWidget() is not None:
            QTimer.singleShot(1500, lambda: self._wait(then))
        else:
            then()

    def _stop(self, news):
        def close():
            UpdateDialog(news, self.w).exec()
            if self.w.close():                  # asks about unsaved work first, as always
                QApplication.quit()
            else:
                QTimer.singleShot(0, close)
        self._wait(close)
