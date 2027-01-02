"""Preview sound, played straight from the audio the app already decoded with ffmpeg.

Two output engines, tried in this order:
  1. PortAudio (the `sounddevice` package) – runs on its own audio thread, independent of the UI,
     and times every buffer by when it actually reaches the speakers. The dependable choice on
     Windows.
  2. Qt's QAudioSink (push mode, fed from a timer) – fallback if PortAudio isn't available.

Both use the same mixer: at playback start the window passes the decoded samples of each video
and the video time that plays "now"; every buffer is then filled with the samples that belong to
the moment it will be heard, so sound and picture follow the same clock.

Help ▸ Test sound plays a tone and reports which engine and device were used (also audio.log).
"""
from __future__ import annotations

import threading
import time
import traceback
from typing import List, Optional, Tuple

import numpy as np

from .. import applog
from ..i18n import tr as _tr
from ..media import AUDIO_SR

LEAD = 0.08          # Qt engine: seconds of sound queued ahead of the clock
DEVICE_BUFFER = 0.5  # Qt engine: sound-card buffer


def _log(msg: str, bad: bool = False):
    (applog.warn if bad else applog.step)(msg.strip())
    try:
        from ..folders import data_dir
        with open(data_dir() / "audio.log", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except Exception:  # noqa: BLE001 – logging must never break playback
        pass


RESYNC = 0.040          # s of sound/picture drift before the sound jumps to catch up


class Mixer:
    """What should be heard at a given wall-clock time (thread-safe)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sources: List[Tuple[np.ndarray, float, float]] = []
        self.limit: Optional[float] = None
        self.t0 = 0.0                       # perf_counter() when play was pressed
        self.volume = 1.0
        self.peak = 0.0                     # loudest sample sent to the sound card since set()
        self.cursor = None                  # seconds since play of the next sample to send
        self.drift = 0.0                    # smoothed sound-behind-picture error (s)
        self.resyncs = 0                    # times the sound had to jump to stay with the video
        self.speed = 1.0                    # slow motion: 0.5 = half speed (sound slower and lower)

    def set(self, sources, limit, t0, speed: float = 1.0):
        """sources: (samples, video time playing at t0, gain[, sample rate]). Samples are either the
        mono float analysis copy (AUDIO_SR) or the stereo int16 playback copy (n, 2) at its rate."""
        out = []
        for src in sources:
            a, s0, g = src[0], src[1], src[2]
            sr = float(src[3]) if len(src) > 3 else float(AUDIO_SR)
            if a is None or a.size <= 2:
                continue
            out.append((a if a.dtype == np.int16 else np.ascontiguousarray(a, np.float32), float(s0), float(g), sr))
        with self.lock:
            self.sources = out
            self.limit, self.t0 = limit, t0
            self.speed = float(speed)
            self.peak = 0.0
            self.cursor = None
            self.drift = 0.0
            self.resyncs = 0

    def clear(self):
        with self.lock:
            self.sources = []

    def render(self, n: int, wall0: float, rate: float) -> np.ndarray:
        """n stereo float32 frames (n, 2); frame k is heard at wall-clock time wall0 + k / rate."""
        with self.lock:
            sources, limit, t0, vol = self.sources, self.limit, self.t0, self.volume
        mix = np.zeros((n, 2), np.float32)
        if not sources:
            return mix
        # Play the samples back to back, like any media player. The clock is only a check: the timing
        # the sound card reports jitters by a few ms per block, and following it block by block puts a
        # tiny jump (a click) at every seam, which adds up to static. Jump only if sound and picture drift
        # apart by more than RESYNC.
        with self.lock:
            speed = self.speed
            target = (wall0 - t0) * speed                # video seconds since play was pressed
            if self.cursor is None or abs(self.cursor - target) > RESYNC:
                if self.cursor is not None:
                    self.resyncs += 1
                self.cursor, self.drift = target, 0.0
            start = self.cursor
            # slow clock drift: speed up / slow down by at most 0.2 % (inaudible) until it's gone,
            # following the smoothed error so the per-block jitter averages out
            self.drift += 0.1 * ((target - start) - self.drift)
            dur = n / rate * speed
            adv = dur if abs(self.drift) < 0.005 else \
                dur + float(np.clip(0.05 * self.drift, -0.002 * dur, 0.002 * dur))
            self.cursor = start + adv
        t = start + np.arange(n) * (adv / n)            # seconds since play was pressed
        exact = adv == dur and speed == 1.0
        for a, s0, g, sr in sources:
            stereo = a.ndim == 2
            length = a.shape[0]
            if abs(sr - rate) < 0.5 and exact:
                # same rate as the sound card: copy the samples straight across (no conversion)
                i0 = int(round((s0 + t[0]) * sr))
                lo, hi = max(i0, 0), min(i0 + n, length)
                if hi > lo:
                    seg = a[lo:hi]
                    seg = seg.astype(np.float32) / 32768.0 if a.dtype == np.int16 else seg
                    k0 = lo - i0
                    mix[k0:k0 + (hi - lo)] += g * (seg if stereo else seg[:, None])
                continue
            idx = (s0 + t) * sr                           # different rate: linear resampling
            ok = (t >= 0) & (idx >= 0) & (idx < length - 1)
            if ok.any():
                x = idx[ok]
                i0 = x.astype(np.int64)
                fr = (x - i0).astype(np.float32)
                v0, v1 = a[i0], a[i0 + 1]
                if a.dtype == np.int16:
                    v0, v1 = v0.astype(np.float32) / 32768.0, v1.astype(np.float32) / 32768.0
                if stereo:
                    fr = fr[:, None]
                val = v0 * (1.0 - fr) + v1 * fr
                mix[ok] += g * (val if stereo else val[:, None])
        mix[t < 0] = 0.0
        if limit is not None:
            mix[t >= limit] = 0.0
        mix *= vol
        np.clip(mix, -1.0, 1.0, out=mix)
        self.peak = max(self.peak, float(np.abs(mix).max()))
        return mix


# ---------------------------------------------------------------------------------------------
# engine 1: PortAudio via sounddevice
# ---------------------------------------------------------------------------------------------
def _pa_label(sd, d) -> str:
    try:
        api = sd.query_hostapis(d["hostapi"])["name"]
    except Exception:  # noqa: BLE001
        applog.quiet("the name of a sound device couldn't be read")
        api = ""
    return f"{d['name']} ({api})" if api else d["name"]


def list_output_devices() -> list:
    """The sound outputs as the system names them (the same list as Windows' sound settings), for
    Settings ▸ Sound. Returns [(name, is_default)]."""
    try:
        from PySide6.QtMultimedia import QMediaDevices
        default = QMediaDevices.defaultAudioOutput().description()
        out = [(d.description(), d.description() == default) for d in QMediaDevices.audioOutputs()]
        if out:
            return out
    except Exception:  # noqa: BLE001
        applog.quiet("the sound devices couldn't be listed by Qt")
    try:                       # no Qt list: PortAudio's, one entry per device (not per driver)
        import sounddevice as sd
        default = sd.query_devices(kind="output")["name"]
        seen, out = set(), []
        for d in sd.query_devices():
            if d.get("max_output_channels", 0) > 0 and d["name"] not in seen:
                seen.add(d["name"])
                out.append((d["name"], d["name"] == default))
        return out
    except Exception:  # noqa: BLE001
        applog.quiet("the sound devices couldn't be listed")
        return []


# PortAudio lists each output once per Windows driver; prefer the modern one, and MME cuts names at 31 characters
_API_ORDER = ("Windows WASAPI", "Windows DirectSound", "MME", "Core Audio", "ALSA", "PulseAudio", "JACK Audio Connection Kit")


def _pa_indices(sd, name: str) -> list:
    """PortAudio's device numbers for an output the system calls `name`, best driver first."""
    if name.endswith(")") and " (" in name and name.rsplit(" (", 1)[1][:-1] in _API_ORDER:
        name = name.rsplit(" (", 1)[0]        # an older saved "Device (Driver)" label
    found = []
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_output_channels", 0) < 1:
            continue
        pa = d["name"]
        if not (pa == name or (len(pa) >= 31 and name.startswith(pa)) or (len(name) >= 31 and pa.startswith(name))):
            continue
        try:
            api = sd.query_hostapis(d["hostapi"])["name"]
        except Exception:  # noqa: BLE001
            api = ""
        rank = (_API_ORDER.index(api) if api in _API_ORDER else len(_API_ORDER), pa != name)
        found.append((rank, i))
    return [i for _, i in sorted(found)]


class PortAudioEngine:
    name = "PortAudio"

    def __init__(self, mixer: Mixer, device: str = ""):
        import sounddevice as sd            # ImportError -> caller tries the next engine
        self.sd, self.mixer = sd, mixer
        self.callbacks = 0
        self.underruns = 0                  # blocks the sound card had to fill with silence
        self.status_flags = ""
        if device:                          # chosen in Settings ▸ Sound: try each driver for it
            choices = _pa_indices(sd, device)
            if not choices:                 # -> the Qt engine opens it by its system name
                raise RuntimeError(_tr("PortAudio has no output called {0!r}", device))
        else:
            choices = [None]                # the system default
        err = None
        for index in choices:
            try:
                self._open(sd, index)
                break
            except Exception as e:  # noqa: BLE001
                err = e
                _log(f"PortAudio device {index}: {type(e).__name__}: {e}")
        else:
            raise err

    def _open(self, sd, index):
        dev = sd.query_devices(index) if index is not None else sd.query_devices(kind="output")
        if not dev or dev.get("max_output_channels", 0) < 1:
            raise RuntimeError(_tr("no sound output device"))
        self.device = f"{dev['name']} ({sd.query_hostapis(dev['hostapi'])['name']})"
        self.rate = float(dev.get("default_samplerate") or 48000)
        self.channels = min(2, int(dev["max_output_channels"]))
        self.stream = sd.OutputStream(device=index, samplerate=self.rate, channels=self.channels,
                                      dtype="float32", latency="high", callback=self._cb)
        self.stream.start()
        self.latency = float(self.stream.latency or 0.05)

    def _cb(self, out, frames, time_info, status):
        self.callbacks += 1
        if status:
            self.status_flags = str(status)
            self.underruns += 1
        try:
            dac, cur = float(time_info.outputBufferDacTime), float(time_info.currentTime)
            ahead = dac - cur if dac > 0 and cur > 0 and 0 <= dac - cur < 1.0 else self.latency
        except Exception:  # noqa: BLE001
            ahead = self.latency
        st = self.mixer.render(frames, time.perf_counter() + ahead, self.rate)
        out[:] = st if self.channels == 2 else st.mean(axis=1, keepdims=True)

    def ok(self) -> bool:
        return self.stream.active and self.callbacks > 0

    def close(self):
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------------------------
# engine 2: Qt QAudioSink (push mode)
# ---------------------------------------------------------------------------------------------
class QtEngine:
    name = "Qt"

    def __init__(self, mixer: Mixer, parent=None, device_name: str = ""):
        from PySide6.QtCore import QTimer
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        self.mixer = mixer
        device = QMediaDevices.defaultAudioOutput()
        if device_name:
            for d in QMediaDevices.audioOutputs():
                if d.description() == device_name:
                    device = d
                    break
        if device.isNull():
            raise RuntimeError(_tr("no sound output device"))
        self.device = device.description()
        fmt = device.preferredFormat()
        if fmt.sampleFormat() not in (QAudioFormat.Int16, QAudioFormat.Float):
            f2 = QAudioFormat(fmt)
            f2.setSampleFormat(QAudioFormat.Int16)
            if not device.isFormatSupported(f2):
                f2.setSampleFormat(QAudioFormat.Float)
            fmt = f2
        self.rate = fmt.sampleRate() or 48000
        self.channels = max(1, fmt.channelCount())
        self.float_out = fmt.sampleFormat() == QAudioFormat.Float
        self.bpf = self.channels * (4 if self.float_out else 2)
        self.sink = QAudioSink(device, fmt, parent)
        self.sink.setBufferSize(int(DEVICE_BUFFER * self.rate) * self.bpf)
        self.dev = self.sink.start()
        if self.dev is None:
            raise RuntimeError(_tr("QAudioSink didn't start (error {0})", int(self.sink.error().value)))
        self._t0 = time.perf_counter()
        self._written = 0
        self.timer = QTimer(parent)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.feed)
        self.timer.start()
        self.feed()

    def feed(self):
        now = int((time.perf_counter() - self._t0) * self.rate)
        target = now + int(LEAD * self.rate)
        if self._written < now:                         # stalled / underrun: resume at "now"
            self._written = now
        n = min(target - self._written, self.sink.bytesFree() // self.bpf)
        if n <= 0:
            return
        wall0 = self._t0 + self._written / self.rate + LEAD
        st = self.mixer.render(n, wall0, self.rate)
        if self.channels == 2:
            data = st.ravel()
        elif self.channels == 1:
            data = st.mean(axis=1)
        else:
            data = np.concatenate([st, np.zeros((n, self.channels - 2), np.float32)], axis=1).ravel()
        self.dev.write((data if self.float_out else (data * 32767).astype(np.int16)).tobytes())
        self._written += n

    def ok(self) -> bool:
        return self.sink.processedUSecs() > 0 and int(self.sink.error().value) == 0

    def close(self):
        self.timer.stop()
        self.sink.stop()


# ---------------------------------------------------------------------------------------------
class AudioPlayback:
    """The window's interface: start(sources, limit), stop(), close(). Engines open lazily."""

    def __init__(self, parent=None):
        self.parent = parent
        self.mixer = Mixer()
        self.engine = None
        self.error = ""
        self.tried: List[str] = []
        self.device = ""                     # "" = system default

    def set_device(self, name: str):
        """Use another output (Settings ▸ Sound); takes effect at once."""
        if name != self.device:
            self.device = name
            if self.engine is not None:
                self.engine.close()
                self.engine = None

    @property
    def volume(self):
        return self.mixer.volume

    @volume.setter
    def volume(self, v):
        self.mixer.volume = float(v)

    def _open(self) -> bool:
        if self.engine is not None:
            return True
        self.tried = []
        for make in (lambda: PortAudioEngine(self.mixer, self.device),
                     lambda: QtEngine(self.mixer, self.parent, self.device)):
            try:
                self.engine = make()
                self.error = ""
                _log(f"sound: {self.engine.name} on {self.engine.device}, {self.engine.rate:g} Hz, "
                     f"{self.engine.channels} ch")
                return True
            except Exception as e:  # noqa: BLE001
                self.tried.append(f"{type(e).__name__}: {e}")
                _log("sound engine failed: " + "".join(traceback.format_exception_only(type(e), e)), bad=True)
        self.error = _tr("No sound output could be opened (") + "; ".join(self.tried) + ")"
        return False

    def start(self, sources, limit: Optional[float] = None, speed: float = 1.0):
        """Play from now. limit: video seconds after which only silence is played (e.g. end screen).
        speed < 1 = slow motion, with the sound slowed down too."""
        self.mixer.set(sources, limit, time.perf_counter(), speed)
        if self.mixer.sources:
            self._open()

    def stop(self):
        if self.mixer.sources:      # what actually went out, for audio.log
            eng = self.engine
            _log(f"played: {self.describe()}, callbacks {getattr(eng, 'callbacks', '?')}, "
                 f"underruns {getattr(eng, 'underruns', '?')} {getattr(eng, 'status_flags', '')}, "
                 f"resyncs {self.mixer.resyncs}, "
                 f"loudest {self.mixer.peak:.3f}, volume {self.mixer.volume:.2f}, "
                 f"copy {'HQ' if any(s[0].dtype == np.int16 for s in self.mixer.sources) else 'analysis'}")
        self.mixer.clear()          # the engine keeps running and plays silence

    def close(self):
        self.mixer.clear()
        if self.engine is not None:
            self.engine.close()
            self.engine = None

    def rate(self) -> int:
        """The sound card's sample rate (opens the output if needed); 48000 if none."""
        if self.engine is None:
            self._open()
        return int(self.engine.rate) if self.engine is not None else 48000

    def describe(self) -> str:
        if self.engine is None:
            return self.error or _tr("not opened yet")
        return _tr("{0} → {1} ({2:g} Hz, {3} ch)", self.engine.name, self.engine.device, self.engine.rate,
                   self.engine.channels)

    def test_tone(self, wait) -> Tuple[bool, str]:
        """Play 0.8 s of 660 Hz; `wait(seconds)` keeps the UI alive. Returns (ok, report)."""
        n = int(0.8 * AUDIO_SR)
        tone = (0.25 * np.sin(2 * np.pi * 660 * np.arange(n) / AUDIO_SR)).astype(np.float32)
        tone[:240] *= np.linspace(0, 1, 240)
        tone[-240:] *= np.linspace(1, 0, 240)
        self.start([(tone, 0.0, 1.0)], None)
        if self.engine is None:
            return False, self.describe()
        wait(1.0)
        self.stop()
        ok = self.engine.ok()
        extra = getattr(self.engine, "status_flags", "")
        report = self.describe() + ("" if ok else _tr(" – but the device isn't taking any sound")) + \
            (f" [{extra}]" if extra else "")
        _log("test tone: " + ("OK " if ok else "FAILED ") + report, bad=not ok)
        return ok, report
