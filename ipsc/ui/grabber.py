"""Background frame fetching for scrubbing, stepping and seeking while paused.

The window never decodes video itself: it asks for a frame, keeps showing the previous one, and
redraws when the new one arrives. Requests that are overtaken by newer ones are skipped, so
dragging the timeline across a 4K video doesn't pile up work.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from .. import applog
from ..media import grab_frame


class FrameGrabber(QObject):
    ready = Signal(int, float, int, object)        # track, time, width, frame

    def __init__(self, parent=None):
        super().__init__(parent)
        self._want = {}                             # track -> (path, t, width)
        self._cv = threading.Condition()
        self._quit = False
        self._busy = set()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def request(self, i: int, path: str, t: float, width: int):
        with self._cv:
            self._want[i] = (path, float(t), int(width))
            self._cv.notify()

    def _run(self):
        while True:
            with self._cv:
                while not self._want and not self._quit:
                    self._cv.wait()
                if self._quit:
                    return
                i, (path, t, w) = next(iter(self._want.items()))
                del self._want[i]
            try:
                f = grab_frame(path, t, w)
            except Exception:  # noqa: BLE001 – a failed grab just keeps the old picture
                applog.quiet("a picture couldn't be read from the film")
                f = None
            if f is not None:
                try:
                    if self._quit:          # closed while the frame was being fetched
                        return
                    self.ready.emit(i, t, w, f)
                except RuntimeError:        # the window went away during shutdown
                    return

    def close(self):
        with self._cv:
            self._quit = True
            self._cv.notify()
