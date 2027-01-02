"""Video/audio input helpers (OpenCV for frames, bundled ffmpeg for audio)."""
from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
import sys
from dataclasses import dataclass
from typing import Optional


from .i18n import tr as _tr
from . import applog
import cv2
import numpy as np

AUDIO_SR = 24000
HWACCEL = True          # decode with the graphics card when possible (Settings ▸ General)


_FFMPEG: Optional[str] = None


def _find_ffmpeg() -> str:
    """Where ffmpeg is, in order of preference.

    A packaged build ships its own copy beside the program, which keeps the download far smaller
    than the one the imageio-ffmpeg wheel carries. Running from source falls back to that wheel, and
    finally to whatever is on PATH.
    """
    name = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    env = os.environ.get("IPSC_FFMPEG", "").strip()
    if env and os.path.isfile(env):
        return env
    roots = []
    if getattr(sys, "frozen", False):                      # packaged: next to the app, or inside it
        roots += [os.path.dirname(sys.executable), getattr(sys, "_MEIPASS", "")]
    roots.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for root in roots:
        for sub in ("", "ffmpeg", os.path.join("_internal", "ffmpeg"), "vendor"):
            cand = os.path.join(root, sub, name) if root else ""
            if cand and os.path.isfile(cand):
                return cand
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        applog.quiet("the ffmpeg that comes with the app wasn't found")
        return "ffmpeg"


def ffmpeg_exe() -> str:
    global _FFMPEG
    if _FFMPEG is None:
        _FFMPEG = _find_ffmpeg()
    return _FFMPEG


def _popen_kwargs():
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return kw


@dataclass
class VideoInfo:
    path: str
    width: int
    height: int
    fps: float
    frames: int

    @property
    def duration(self) -> float:
        return self.frames / self.fps if self.fps else 0.0


def probe(path: str) -> VideoInfo:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise IOError(_tr("Cannot open video: {0}", path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if fps <= 1 or fps > 1000:
        fps = 30.0
    info = VideoInfo(
        path=path,
        width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        fps=float(fps),
        frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
    )
    cap.release()
    return info


def _ffmpeg(cmd):
    """Run ffmpeg to the end. In verbose logging with the command, and what it complained about."""
    t = time.monotonic()
    done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
    if applog.is_on():
        said = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        applog.step("ffmpeg", code=done.returncode, took=f"{time.monotonic() - t:.2f}s", bytes=len(done.stdout or b""),
                    args=" ".join(map(str, cmd[1:])), said=" / ".join(said[-3:])[:400])
    return done


def load_audio(path: str, sr: int = AUDIO_SR) -> np.ndarray:
    """Decode the audio track to mono float32 in [-1, 1] for analysis. Empty array if no audio.

    Cameras with two microphones can record channels that are out of step with each other;
    simply averaging them then cancels sharp sounds (shots) in part. So the channels are compared
    on the loud parts, and if they disagree the stronger channel is used instead of the average."""
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"]
    proc = _ffmpeg(cmd)
    st = np.frombuffer(proc.stdout, dtype=np.float32)
    if st.size < 4:
        said = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        applog.warn("no sound could be read from %s: %s", path, said[-1][:200] if said else "it has none")
        return np.zeros(0, np.float32)
    st = st[: st.size // 2 * 2].reshape(-1, 2)
    left, right = st[:, 0], st[:, 1]
    loud = np.abs(left) + np.abs(right) > 0.05          # judge on the loud parts (shots, speech)
    if loud.sum() > sr // 10:
        l, r = left[loud], right[loud]
        corr = float(np.dot(l, r) / (np.sqrt(np.dot(l, l) * np.dot(r, r)) + 1e-12))
        if corr < 0.5:                                    # channels disagree: averaging would cancel
            return (left if np.dot(l, l) >= np.dot(r, r) else right).copy()
    return ((left + right) * 0.5).astype(np.float32)


def load_playback_audio(path: str, sr: int = 48000) -> np.ndarray:
    """The audio as it was recorded, for listening: stereo int16 at the sound card's rate
    (decoded by ffmpeg's high-quality resampler, so playback needs no conversion).
    Shape (n, 2); empty if the video has no audio."""
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(int(sr)),
           "-af", "aresample=resampler=soxr", "-f", "s16le", "-"]
    proc = _ffmpeg(cmd)
    if not proc.stdout:          # e.g. an ffmpeg build without soxr ("resampling engine unavailable")
        cmd = [c for c in cmd if c not in ("-af", "aresample=resampler=soxr")]
        proc = _ffmpeg(cmd)
    a = np.frombuffer(proc.stdout, dtype=np.int16)
    return a[: a.size // 2 * 2].reshape(-1, 2).copy()


class FrameReader:
    """Frame for any timestamp (seconds), using each frame's real time stamp so variable-frame-
    rate phone videos stay in sync. Sequential reads are fast, backwards seeks are slower."""

    def __init__(self, path: str):
        self.path = path
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise IOError(_tr("Cannot open video: {0}", path))
        self.info = probe(path)
        self._cur = None      # (time, frame) currently shown
        self._nxt = None      # (time, frame) read ahead
        self._eof = False

    def _read(self):
        ok, f = self.cap.read()
        if not ok:
            self._eof = True
            return None
        ts = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if self._cur is not None and ts <= self._cur[0]:      # missing/odd time stamps
            ts = self._cur[0] + 1.0 / self.info.fps
        return ts, f

    def _seek(self, t: float):
        """Land on the last frame at or before t. Seeking by time can miss on variable-frame-
        rate files, so fall back to seeking by estimated frame number, further back each try."""
        n = max(self.info.frames, 1)
        tries = [("ms", max(0.0, t - 0.05))]
        tries += [("frame", int(t * self.info.fps * k)) for k in (0.9, 0.6, 0.3)]
        tries += [("frame", 0)]
        for how, pos in tries:
            if how == "ms":
                self.cap.set(cv2.CAP_PROP_POS_MSEC, pos * 1000.0)
            else:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, min(pos, n - 1))
            self._eof = False
            self._cur = None
            self._cur = self._read()
            if self._cur is not None and self._cur[0] <= t + 0.02:
                break
        self._nxt = self._read() if self._cur is not None else None

    def frame_at(self, t: float):
        """BGR frame showing at time t."""
        if self._cur is None or t < self._cur[0] - 1e-3 or t > self._cur[0] + 2.0:
            self._seek(t)
        while self._nxt is not None and self._nxt[0] <= t + 1e-4:
            self._cur = self._nxt
            self._nxt = self._read()
        if self._cur is None:
            return np.zeros((max(self.info.height, 2), max(self.info.width, 2), 3), np.uint8)
        return self._cur[1]

    def close(self):
        self.cap.release()


# How each video was found to decode: (path, size, changed, width, ...) -> (with hardware, height).
_decodes: dict = {}


def iter_frames(path: str, t0: float, t1: float, width: int = 640, gray: bool = False,
                fps: Optional[float] = None, src_fps: Optional[float] = None,
                stop_event: Optional[threading.Event] = None):
    """Yield (time, frame) from t0 to t1, decoded and downscaled by ffmpeg on all CPU cores.

    Much faster than decoding full-resolution frames with OpenCV and resizing in Python.
    fps: optional output rate (e.g. 30 to track a 60/120 fps video at 30 positions per second).
    """
    ch = 1 if gray else 3
    # Always resample to a constant rate. Phone videos are often variable-frame-rate (and the
    # reported fps can be wrong), so counting frames would give wrong times and fast playback.
    if not fps:
        fps = src_fps or probe(path).fps
    fps = float(min(max(fps, 1.0), 240.0))
    vf = [f"fps={fps:.6f}", f"scale={width}:-2:flags=area"]

    def build(hw: bool):
        return [ffmpeg_exe(), "-v", "error", *(["-hwaccel", "auto"] if hw else []), "-threads", "0",
                "-ss", f"{max(0.0, t0):.4f}", "-i", path,
                "-t", f"{max(0.0, t1 - t0):.4f}", "-an", "-sn", "-vf", ",".join(vf),
                "-pix_fmt", "gray" if gray else "bgr24", "-f", "rawvideo", "-"]

    # One frame first, to learn the output height - it depends on the video's aspect and
    # rotation. If that frame does not come back, decoding this clip has failed, and it used
    # to fail in silence: the generator simply ended, the caller saw a video with no frames in
    # it, and whatever it was doing reported that it had found nothing. The error ffmpeg
    # printed went to /dev/null.
    #
    # The usual cause is "-hwaccel auto" on a machine whose graphics driver cannot in fact
    # decode this file. It is meant to fall back to software and often does not, and it leaves
    # the rest of the app looking broken while the preview - which decodes through OpenCV
    # instead - plays the same video perfectly.
    # Finding out costs a second start of ffmpeg and a second seek, so it is done once per video.
    try:
        info_ = os.stat(path)
        key = (path, info_.st_size, info_.st_mtime_ns, width, gray, bool(HWACCEL))
    except OSError:
        key = None
    known = _decodes.get(key)
    first, err, hw = b"", "", bool(HWACCEL)
    if known:
        hw = known[0]
    for attempt_hw in ([] if known else [True, False] if HWACCEL else [False]):
        done = subprocess.run(build(attempt_hw)[:-1] + ["-frames:v", "1", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
        first, err, hw = done.stdout, (done.stderr or b"").decode("utf-8", "replace"), attempt_hw
        if first:
            if not attempt_hw and HWACCEL:
                applog.warn("decoding %s needed hardware acceleration turned off: %s",
                            os.path.basename(path), err.strip().splitlines()[-1][:160] if err.strip() else "")
            break
    if not first and not known:
        applog.error("no frames from %s between %.2f and %.2f s: %s", path, t0, t1,
                     err.strip().splitlines()[-1][:200] if err.strip() else "ffmpeg produced nothing")
        return
    cmd = build(hw)
    applog.step("ffmpeg frames", args=" ".join(map(str, cmd[1:])))
    h = known[1] if known else len(first) // (width * ch)
    if key is not None:
        _decodes[key] = (hw, h)
    fb = width * h * ch
    step = 1.0 / fps
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=fb * 4,
                            **_popen_kwargs())
    # read ahead in a background thread so decoding overlaps with whatever the caller does per frame
    q: "queue.Queue" = queue.Queue(maxsize=24)
    stop = threading.Event()

    def reader():
        try:
            while not stop.is_set():
                buf = proc.stdout.read(fb)
                if len(buf) < fb:
                    break
                q.put(buf)
        finally:
            q.put(None)
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    try:
        i = 0
        while True:
            try:
                buf = q.get(timeout=0.1)
            except queue.Empty:
                if stop_event is not None and stop_event.is_set():
                    break             # caller gave up: kill ffmpeg now instead of after the next frame
                continue
            if buf is None:
                if i == 0 and known:
                    _decodes.pop(key, None)       # nothing came: find out afresh next time
                break
            arr = np.frombuffer(buf, np.uint8)
            yield t0 + i * step, (arr.reshape(h, width) if gray else arr.reshape(h, width, 3))
            i += 1
    finally:
        stop.set()
        if proc.poll() is None:
            proc.kill()
        while th.is_alive():          # drain so the reader thread can exit
            try:
                q.get_nowait()
            except queue.Empty:
                th.join(0.05)
        proc.wait()


def envelope_ms(audio: np.ndarray, sr: int = AUDIO_SR) -> np.ndarray:
    """Peak amplitude per millisecond – used for drawing the waveform."""
    step = sr // 1000
    n = len(audio) // step
    if n == 0:
        return np.zeros(0, np.float32)
    return np.abs(audio[: n * step]).reshape(n, step).max(axis=1)


def is_file(p: str) -> bool:
    return bool(p) and os.path.isfile(p)


class FrameStream:
    """Smooth playback: decodes one video in the background from time t0, already scaled to
    preview size by ffmpeg (all cores / GPU), and hands out the frame for any playback time."""

    def __init__(self, path: str, t0: float, width: int, src_fps: float, fps_cap: float = 60.0,
                 t_end: Optional[float] = None):
        self.q: "queue.Queue" = queue.Queue(maxsize=6)
        self.stop = threading.Event()
        self.last = None            # (time, frame) on screen
        self.pending = None         # (time, frame) next one, not due yet
        self.done = False
        fps = fps_cap if src_fps > fps_cap + 1 else None
        end = t_end if t_end is not None else t0 + 3600

        def run():
            gen = iter_frames(path, t0, end, width=width, gray=False, fps=fps, src_fps=src_fps,
                              stop_event=self.stop)
            try:
                for item in gen:
                    while not self.stop.is_set():
                        try:
                            self.q.put(item, timeout=0.1)
                            break
                        except queue.Full:
                            continue
                    if self.stop.is_set():
                        break
            finally:
                gen.close()
                self.q.put(None)
        self.th = threading.Thread(target=run, daemon=True)
        self.th.start()

    def frame_for(self, t: float, wait: float = 0.05):
        """Frame showing at playback time t. Holds a frame until the next one is due (so a
        30 fps video isn't sped up by a 60 Hz display timer) and skips frames if we're behind."""
        while not self.done:
            if self.pending is None:
                try:
                    self.pending = self.q.get(timeout=wait if self.last is None else 0.0)
                except queue.Empty:
                    break
                if self.pending is None:
                    self.done = True
                    break
            if self.last is not None and self.pending[0] > t + 1e-4:
                break                              # next frame not due yet
            self.last, self.pending = self.pending, None
        return None if self.last is None else self.last[1]

    def close(self):
        self.stop.set()
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass


def grab_frame(path: str, t: float, width: int):
    """One frame at time t, decoded and scaled by ffmpeg (fast even for 4K). None past the end."""
    cmd = [ffmpeg_exe(), "-v", "error", "-threads", "0", "-ss", f"{max(0.0, t):.4f}", "-i", path,
           "-frames:v", "1", "-an", "-sn", "-vf", f"scale={int(width)}:-2:flags=area",
           "-f", "image2pipe", "-c:v", "bmp", "-"]
    out = _ffmpeg(cmd).stdout
    if not out:
        return None
    return cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)


def grab_strip(path: str, t: float, fps: float, before: int = 3, after: int = 1,
               crop=(0.29, 0.36, 0.42, 0.64), width: int = 300):
    """Consecutive frames around time t (`before` frames before, `after` after), cropped to
    crop = (x, y, w, h) as fractions of the frame and scaled to `width`. For reviewing bangs."""
    x, y, w, h = crop
    t0 = max(0.0, t - before / max(fps, 1.0))
    vf = (f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f},scale={int(width)}:-2:flags=area")
    cmd = [ffmpeg_exe(), "-v", "error", "-ss", f"{t0:.4f}", "-i", path, "-frames:v", str(before + after + 1),
           "-an", "-sn", "-vf", vf, "-f", "image2pipe", "-c:v", "bmp", "-"]
    out = _ffmpeg(cmd).stdout
    frames, i = [], 0
    while i + 6 <= len(out) and out[i:i + 2] == b"BM":
        size = int.from_bytes(out[i + 2:i + 6], "little")
        img = cv2.imdecode(np.frombuffer(out[i:i + size], np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            frames.append((t0 + len(frames) / max(fps, 1.0), img))
        i += size
    return frames
