"""Start-beep detection, shot detection (audio), visual confirmation and movement tracking."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple, Sequence

import cv2
import numpy as np
from scipy import signal

from .i18n import tr as _tr
from .media import AUDIO_SR, iter_frames, probe

ProgressCb = Optional[Callable[[float, str], None]]


def _p(cb: ProgressCb, v: float, msg: str = ""):
    if cb:
        cb(v, msg)


# ---------------------------------------------------------------------------
# Start beep
# ---------------------------------------------------------------------------
@dataclass
class BeepResult:
    time: float
    freq: float
    duration: float


def detect_beep(audio: np.ndarray, sr: int = AUDIO_SR, search_from: float = 0.0,
                search_to: Optional[float] = None) -> Optional[BeepResult]:
    """Find the first sustained narrow-band tone (shot-timer beep, typically 1.5-5 kHz)."""
    if audio.size < sr // 2:
        return None
    nfft, hop = 2048, sr // 100  # 10 ms hop
    a0 = int(search_from * sr)
    a1 = len(audio) if search_to is None else min(len(audio), int(search_to * sr))
    seg = audio[a0:a1]
    if seg.size < nfft:
        return None
    freqs, times, Z = signal.stft(seg, fs=sr, nperseg=nfft, noverlap=nfft - hop, boundary=None,
                                  padded=False)
    S = np.abs(Z).T  # (frames, bins)
    band = (freqs >= 1000) & (freqs <= 5500)
    B = S[:, band]
    bf = freqs[band]
    peak = B.max(axis=1) + 1e-12
    pbin = B.argmax(axis=1)
    tonality = peak / (np.median(B, axis=1) + 1e-12)
    pdb = 20 * np.log10(peak)
    floor = np.percentile(pdb, 20)
    cand = (tonality > 15) & (pdb > floor + 12)

    # find every run of tonal frames whose peak frequency is stable (>= 80 ms of steady tone)
    runs = []
    i, n = 0, len(cand)
    while i < n:
        if not cand[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and cand[j + 1] and abs(int(pbin[j + 1]) - int(pbin[i])) <= 3:
            j += 1
        if j - i + 1 >= 8:
            runs.append((i, j, float(np.median(pdb[i:j + 1]))))
        i = j + 1
    if not runs:
        return None
    # Your own timer is right next to you, so its beep is by far the loudest tone; beeps from
    # neighbouring bays are much quieter. Take the loudest, or the earliest of near-equal ones.
    loudest = max(r[2] for r in runs)
    i, j, _ = next(r for r in runs if r[2] >= loudest - 6.0)
    f0 = float(np.median(bf[pbin[i:j + 1]]))
    t_coarse = search_from + times[i] - (nfft / 2) / sr  # window centre -> window start
    dur = (j - i + 1) * hop / sr

    # refine onset at sample resolution with a narrow band-pass around f0
    w0 = max(0, int((t_coarse - 0.25) * sr))
    w1 = min(len(audio), int((t_coarse + 0.35 + dur) * sr))
    lo, hi = max(200.0, f0 - 250), min(sr / 2 - 100, f0 + 250)
    sos = signal.butter(4, [lo, hi], btype="band", fs=sr, output="sos")
    x = signal.sosfiltfilt(sos, audio[w0:w1])
    env = np.abs(signal.hilbert(x))
    env = np.convolve(env, np.ones(int(sr * 0.002)) / int(sr * 0.002), mode="same")
    thr = 0.5 * env.max()
    k = int(np.argmax(env > thr))
    return BeepResult(time=(w0 + k) / sr, freq=f0, duration=dur)


# ---------------------------------------------------------------------------
# Shots
# ---------------------------------------------------------------------------
@dataclass
class ShotParams:
    sensitivity: float = 0.5     # 0 = only very clear shots, 1 = pick up quiet ones
    min_split: float = 0.100     # seconds; bangs closer than this are one shot (+ echo / second noise)
    min_after_beep: float = 0.10
    highpass_hz: float = 300.0   # raise (e.g. 2500) to see shot onsets through steel ringing / rumble


def _db_envelope(audio: np.ndarray, sr: int, hp_hz: float = 300.0) -> Tuple[np.ndarray, np.ndarray]:
    sos = signal.butter(4, hp_hz, btype="high", fs=sr, output="sos")
    hp = signal.sosfiltfilt(sos, audio).astype(np.float32)
    step = sr // 1000
    n = len(hp) // step
    e = np.sqrt((hp[: n * step].reshape(n, step) ** 2).mean(axis=1) + 1e-12)
    return hp, 20 * np.log10(e + 1e-9)


def bang_candidates(audio: np.ndarray, sr: int = AUDIO_SR, rise_db: float = 12.0,
                    min_gap: float = 0.06, local_s: float = 1.5, local_db: float = 8.0) -> np.ndarray:
    """Every sharp bang in the whole recording (seconds), for stepping from bang to bang while
    checking shots by hand. Deliberately generous: shots, steel hits, neighbouring bays all show up;
    the person decides which are shots."""
    if audio is None or audio.size < sr // 10:
        return np.zeros(0)
    _, db = _db_envelope(audio, sr)
    floor = np.percentile(db, 30)
    # rise above the quietest moment just before (the dip between two shots, even while the previous
    # shot still echoes): low percentile of the 60 ms ending 2 ms earlier
    back, gap = 60, 2
    pad = np.concatenate([np.full(back + gap, db[0]), db])
    win = np.lib.stride_tricks.sliding_window_view(pad, back)[: len(db)]
    before = np.percentile(win, 10, axis=1)
    rise = db - np.maximum(before, floor)
    peaks, _ = signal.find_peaks(np.where(rise >= rise_db, db, -200.0), distance=int(min_gap * 1000))
    peaks = peaks[rise[peaks] >= rise_db]
    # keep bangs near the loudest ones around them: a shot is never much quieter than the shots 1.5 s
    # either side, while echoes, brass and far bays are
    if peaks.size:
        pk = db[peaks]
        win = int(local_s * 1000)
        loc = np.array([pk[(peaks > k - win) & (peaks < k + win)].max() for k in peaks])
        peaks = peaks[pk >= loc - local_db]
    # report the onset (first ms within 6 dB of the peak, at most 15 ms earlier), where a shot marker goes
    out = []
    for k in peaks:
        j = k
        while j > max(0, k - 15) and db[j - 1] >= db[k] - 6:
            j -= 1
        out.append(j / 1000.0)
    return np.asarray(out)


def detect_shots(audio: np.ndarray, beep_time: float, stop_time: Optional[float] = None,
                 params: ShotParams = ShotParams(), sr: int = AUDIO_SR) -> List[float]:
    """Impulsive-onset detection on a high-passed 1 ms energy envelope."""
    if audio.size == 0:
        return []
    hp, db = _db_envelope(audio, sr, params.highpass_hz)
    ms0 = int((beep_time + params.min_after_beep) * 1000)
    ms1 = len(db) if stop_time is None else min(len(db), int((stop_time + 0.02) * 1000))
    if ms1 - ms0 < 20:
        return []

    s = float(np.clip(params.sensitivity, 0, 1))
    rise_thr = 26 - 16 * s          # dB rise within ~8 ms  (26 .. 10)
    level_win = 8 + 24 * s          # accepted dB below the loudest shot (8 .. 32)

    region = db[ms0:ms1]
    ref = np.percentile(region, 99.7)
    # rise: level now vs. minimum of the preceding 3..10 ms
    prev_min = np.full_like(db, np.inf)
    for k in range(3, 11):
        prev_min[k:] = np.minimum(prev_min[k:], db[:-k])
    rise = db - prev_min
    fwd_max = db.copy()
    for k in range(1, 8):
        fwd_max[:-k] = np.maximum(fwd_max[:-k], db[k:])

    cand = []
    for m in range(max(ms0, 11), ms1 - 1):
        if rise[m] >= rise_thr and fwd_max[m] >= ref - level_win and rise[m] >= rise[m - 1] and rise[m] > rise[m + 1]:
            cand.append(m)

    # bangs closer than min_split (counted from the first bang of the group) are one shot plus its
    # echo / a second noise: keep the LOUDEST. On real head-cam footage the gun's recoil lines up with
    # the loudest bang of such a pair - echoes after it and clicks before it are weaker.
    accepted: List[int] = []
    min_ms = int(params.min_split * 1000)
    groups: List[List[int]] = []
    for m in cand:
        if groups and m - groups[-1][0] < min_ms:
            groups[-1].append(m)
        else:
            groups.append([m])
    step_ = sr // 1000

    def peak(m):                      # same measure as bang_peaks(): sample peak in the first 12 ms
        seg = audio[m * step_:(m + 12) * step_]
        return float(np.abs(seg).max()) if seg.size else 0.0
    for g in groups:
        if len(g) == 1:
            accepted.append(g[0])
            continue
        t, _ = _pick_in_group(audio, [m / 1000 for m in g], [peak(m) for m in g], sr)
        accepted.append(int(round(t * 1000)))

    # refine each onset to sample precision: first sample above 25 % of the local peak
    step = sr // 1000
    out = []
    for m in accepted:
        a = max(0, (m - 6) * step)
        b = min(len(hp), (m + 10) * step)
        seg = np.abs(hp[a:b])
        if seg.size == 0:
            continue
        k = int(np.argmax(seg > 0.25 * seg.max()))
        out.append((a + k) / sr)
    return out


# ---------------------------------------------------------------------------
# loudness gate: a shot has to be about as loud as the other shots of the stage
# ---------------------------------------------------------------------------
GATE_MARGIN = {"hud": 10.0, "other": 15.0}   # dB below the stage's typical shot level still accepted
GATE_SHOW = 10.0                             # near-misses this much quieter are shown as "too quiet"


def gate_margin(mode_family: str, sensitivity: float = 0.5) -> float:
    """Sensitivity 0..1 widens/narrows the margin by ±5 dB (HUD 5..15 dB, other 10..20 dB)."""
    return GATE_MARGIN.get(mode_family, 15.0) + (float(np.clip(sensitivity, 0, 1)) - 0.5) * 10.0


def shot_levels(audio: np.ndarray, times: Sequence[float], sr: int = AUDIO_SR) -> np.ndarray:
    """Peak level (dB, 1 ms RMS above 300 Hz) of each bang in its first 12 ms."""
    if audio.size == 0 or not len(times):
        return np.zeros(0)
    _, db = _db_envelope(audio, sr, 300.0)
    out = []
    for t in times:
        m = int(t * 1000)
        seg = db[max(0, m - 2):m + 12]
        out.append(float(seg.max()) if seg.size else -120.0)
    return np.array(out)


def loudness_gate(audio: np.ndarray, times: Sequence[float], margin_db: float,
                  sr: int = AUDIO_SR) -> Tuple[List[bool], np.ndarray, float]:
    """Keep bangs within margin_db of the stage's typical shot level.

    Your own shots are the loudest, most consistent bangs of a stage (within a few dB of each
    other). Holster and magazine clicks, hand slaps, gear and footsteps are 15-30 dB quieter,
    so they can't be counted as shots however much the gun or hands move at that moment.
    Reference = median of the loudest third of the bangs (at least 3), robust to a few odd ones.
    """
    lv = shot_levels(audio, times, sr)
    if lv.size == 0:
        return [], lv, 0.0
    top = np.sort(lv)[::-1][:max(3, int(np.ceil(lv.size / 3)))]
    ref = float(np.median(top))
    return [bool(x >= ref - margin_db) for x in lv], lv, ref


# ---------------------------------------------------------------------------
# timer-guided pick: known official time and number of rounds fired
# ---------------------------------------------------------------------------
def tonality(audio: np.ndarray, t: float, sr: int = AUDIO_SR) -> float:
    """Spectral flatness of the first ~20 ms after t: ~0.3-0.8 for a gunshot's broadband crack,
    near 0 for a ringing steel plate (almost a pure tone)."""
    i = int(t * sr)
    seg = audio[i:i + 512]
    if seg.size < 128:
        return 1.0
    spec = np.abs(np.fft.rfft(seg * np.hanning(seg.size))) ** 2 + 1e-12
    spec = spec[3:]                                            # ignore DC / rumble
    return float(np.exp(np.mean(np.log(spec))) / np.mean(spec))


TONAL_RATIO = 0.2   # in a close pair, a bang this much more tonal than the other is a ringing plate


def _pick_in_group(audio, times, peaks, sr):
    """The shot in a close group: the loudest bang that isn't a ringing steel plate. 'Ringing' is
    judged relative to the other bangs of the group, since cameras differ a lot in how bright a
    shot sounds (a filtered head-cam shot is far more 'tonal' than a clean recording)."""
    flat = [tonality(audio, t, sr) for t in times]
    top = max(flat)
    cand = [(t, p) for t, p, f in zip(times, peaks, flat) if f >= TONAL_RATIO * top]
    t, _ = max(cand, key=lambda x: x[1])
    return t, max(peaks)


ECHO_GROUP = 0.100      # default: bangs closer than this are one event (shot + echo / second noise)


def bang_peaks(audio: np.ndarray, times: Sequence[float], sr: int = AUDIO_SR) -> List[float]:
    out = []
    for t in times:
        i = int(t * sr)
        seg = audio[max(0, i):i + int(0.012 * sr)]
        out.append(float(np.abs(seg).max()) if seg.size else 0.0)
    return out


def group_echoes(audio: np.ndarray, times: Sequence[float], sr: int = AUDIO_SR,
                 window: float = ECHO_GROUP) -> List[Tuple[float, float]]:
    """Merge bangs closer than `window` (from the group's first bang) into one event, timed at its
    loudest bang (verified on real footage: the recoil matches the loudest of a close pair).
    Returns (time, peak) per event."""
    groups: List[List[Tuple[float, float]]] = []
    for t, pk in zip(times, bang_peaks(audio, times, sr)):
        if groups and t - groups[-1][0][0] < window:      # measured from the group's FIRST bang
            groups[-1].append((t, pk))
        else:
            groups.append([(t, pk)])
    return [g[0] if len(g) == 1 else _pick_in_group(audio, [t for t, _ in g], [p for _, p in g], sr)
            for g in groups]


def enforce_min_split(audio: np.ndarray, shots: Sequence[float], min_split: float,
                      sr: int = AUDIO_SR) -> Tuple[List[float], List[float]]:
    """No two shots closer than min_split: each group keeps its loudest bang.
    Returns (kept, dropped)."""
    shots = sorted(shots)
    kept = [t for t, _ in group_echoes(audio, shots, sr, min_split)]
    dropped = [t for t in shots if t not in kept]
    return kept, dropped


def pick_by_timer(audio: np.ndarray, beep: float, official_time: float, rounds: int,
                  sr: int = AUDIO_SR, min_split: float = ECHO_GROUP) -> Tuple[List[float], List[float]]:
    """Shots for a stage whose timer result is known: every bang between the beep and
    beep + official time, echoes merged, and the `rounds` loudest of them (all if rounds = 0).
    Returns (shots, other bangs in the window)."""
    end = beep + official_time + 0.08
    cand = detect_shots(audio, beep, end, ShotParams(sensitivity=0.8), sr)
    # a high-band pass finds shots hidden under steel ringing / reverb
    for t in detect_shots(audio, beep, end, ShotParams(sensitivity=0.8, highpass_hz=2500), sr):
        if all(abs(t - c) > 0.03 for c in cand):
            cand.append(t)
    cand.sort()
    ev = group_echoes(audio, cand, sr, min_split)
    if rounds <= 0 or rounds >= len(ev):
        return [t for t, _ in ev], []
    ranked = sorted(ev, key=lambda e: -e[1])
    shots = sorted(t for t, _ in ranked[:rounds])
    # keep only the next-loudest bangs as "maybe" (to review); quieter ones are noise
    rest = sorted(t for t, _ in ranked[rounds:rounds + max(6, rounds // 2)])
    return shots, rest


def snap_to_onset(audio: np.ndarray, t: float, window: float = 0.04, sr: int = AUDIO_SR) -> float:
    """Move a manually placed shot onto the sharpest sound onset within +/- window seconds."""
    a = max(0, int((t - window - 0.02) * sr))
    b = min(len(audio), int((t + window + 0.02) * sr))
    if b - a < sr // 100:
        return t
    hp, db = _db_envelope(audio[a:b], sr)
    rise = np.full_like(db, -np.inf)
    rise[8:] = db[8:] - np.minimum.reduce([db[8 - k:len(db) - k] for k in range(3, 9)])
    lo = int(0.02 * 1000)
    hi = len(db) - lo
    if hi <= lo:
        return t
    m = lo + int(np.argmax(rise[lo:hi]))
    step = sr // 1000
    seg = np.abs(hp[max(0, (m - 6) * step):(m + 10) * step])
    k = int(np.argmax(seg > 0.25 * seg.max())) if seg.size else 0
    return (a + max(0, (m - 6) * step) + k) / sr


# ---------------------------------------------------------------------------
# Visual confirmation (gun movement / muzzle flash / gas)
# ---------------------------------------------------------------------------
@dataclass
class MotionData:
    times: np.ndarray
    motion: np.ndarray
    flash: np.ndarray


def compute_motion(path: str, t0: float, t1: float, roi: Optional[Tuple[float, float, float, float]] = None,
                   progress: ProgressCb = None) -> MotionData:
    """Per-frame motion energy and brightness spikes (optionally inside a normalized ROI).

    Every frame is used (shots are short), but ffmpeg hands us small grey frames directly.
    """
    info = probe(path)
    times, motion, flash = [], [], []
    prev = None
    total = max(1e-6, t1 - t0)
    for n, (t, g) in enumerate(iter_frames(path, t0, t1, width=320, gray=True, src_fps=info.fps)):
        if roi:
            h, w = g.shape
            x, y, rw, rh = roi
            g = g[int(y * h):int((y + rh) * h), int(x * w):int((x + rw) * w)]
            if g.size == 0:
                continue
        if prev is not None and prev.shape == g.shape:
            d = cv2.absdiff(g, prev)
            motion.append(float(d.mean()))
            pos = cv2.subtract(g, prev).ravel()
            k = max(1, pos.size // 200)                      # ~99.5th percentile without a full sort
            flash.append(float(np.partition(pos, pos.size - k)[pos.size - k]))
            times.append(t)
        prev = g
        if n % 60 == 0:
            _p(progress, (t - t0) / total, _tr("Analysing gun movement / flash"))
    return MotionData(np.array(times), np.array(motion), np.array(flash))


def visual_confidence(shots: List[float], md: MotionData) -> List[float]:
    """0..1 per shot: how strongly the video shows a sudden change around the shot."""
    out = []
    if md.times.size < 10:
        return [-1.0] * len(shots)
    for s in shots:
        idx = int(np.searchsorted(md.times, s))
        if idx <= 0 or idx >= len(md.times):
            out.append(-1.0)
            continue
        w = slice(max(0, idx - 1), min(len(md.times), idx + 4))
        ctx = slice(max(0, idx - 40), min(len(md.times), idx + 40))
        conf = 0.0
        for arr in (md.motion, md.flash):
            base = np.percentile(arr[ctx], 30) + 1e-3
            ratio = arr[w].max() / base
            conf = max(conf, float(np.clip((ratio - 1.15) / 1.5, 0, 1)))
        out.append(conf)
    return out


# ---------------------------------------------------------------------------
# Recoil check (HUD): a bang only counts if the gun jumps up and comes back down
# ---------------------------------------------------------------------------
DEFAULT_GUN_ROI = (0.20, 0.30, 0.60, 0.70)   # lower-centre of a head/chest cam frame (x, y, w, h)
BACKGROUND_ROI = (0.0, 0.0, 1.0, 0.28)       # top of frame = scenery, used to cancel camera motion


@dataclass
class RecoilResult:
    score: float      # how clearly the gun flipped up and returned (higher = more certain)
    up: float         # peak upward speed of the gun after the bang (frame heights / s)
    down: float       # peak return speed (frame heights / s)
    side: float = 0.0     # sideways speed when the gun jumps (swinging between targets, not recoil)
    pre: float = 0.0      # gun movement just before the bang (frame heights / s)
    post: float = 0.0     # gun movement just after the bang
    flash: float = 0.0    # brightness jump in the gun area right after the bang (muzzle flash)
    lag: float = 0.0      # seconds from the bang to the fastest upward movement


def _crop(img, roi):
    h, w = img.shape[:2]
    x, y, rw, rh = roi
    return img[int(y * h):int((y + rh) * h), int(x * w):int((x + rw) * w)]


def _gun_motion(prev, cur, gun_roi):
    """Vertical/horizontal motion of the gun relative to the camera, in pixels/frame (y down = +)."""
    fl_g = cv2.calcOpticalFlowFarneback(_crop(prev, gun_roi), _crop(cur, gun_roi), None,
                                        0.5, 3, 13, 3, 5, 1.1, 0)
    fl_b = cv2.calcOpticalFlowFarneback(_crop(prev, BACKGROUND_ROI), _crop(cur, BACKGROUND_ROI), None,
                                        0.5, 3, 13, 3, 5, 1.1, 0)
    bx, by = float(np.median(fl_b[..., 0])), float(np.median(fl_b[..., 1]))
    vx, vy = fl_g[..., 0] - bx, fl_g[..., 1] - by           # gun pixels relative to the camera
    mag = np.hypot(vx, vy)
    thr = max(0.6, float(np.percentile(mag, 92)))
    sel = mag >= thr
    if sel.sum() < 15:
        return 0.0, 0.0
    return float(np.median(vy[sel])), float(np.median(vx[sel]))


def recoil_check(path: str, candidates: List[float], gun_roi: Optional[Tuple[float, float, float, float]] = None,
                 progress: ProgressCb = None, width: int = 360) -> List[RecoilResult]:
    """Score every audio candidate by the gun's motion right after it.

    A real shot shows a sharp upward jump of the gun (muzzle flip, within ~120 ms) followed by a
    return downward. Bangs from other bays, steel, or a dropped mag show no such up-and-down.
    """
    if not candidates:
        return []
    gun_roi = gun_roi or DEFAULT_GUN_ROI
    info = probe(path)
    pre, post = 0.12, 0.40
    windows = sorted((c - pre, c + post) for c in candidates)
    merged = []
    for a, b in windows:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    samples = []   # (time, vy_rel, vx_rel) in frame-heights per second
    total = sum(b - a for a, b in merged)
    done = 0.0
    for a, b in merged:
        prev = None
        h = None
        for t, g in iter_frames(path, max(0.0, a), b, width=width, gray=True, src_fps=info.fps):
            h = g.shape[0]
            bright = float(_crop(g, gun_roi).mean())
            if prev is not None:
                vy, vx = _gun_motion(prev, g, gun_roi)
                samples.append((t - 0.5 / info.fps, vy / h * info.fps, vx / h * info.fps, bright))
            prev = g
        done += b - a
        _p(progress, done / max(total, 1e-6), _tr("Checking gun movement (recoil)"))
    if not samples:
        return [RecoilResult(0.0, 0.0, 0.0) for _ in candidates]
    arr = np.array(samples)
    speed = np.hypot(arr[:, 1], arr[:, 2])
    noise = max(0.05, float(np.percentile(np.abs(arr[:, 1]), 30)))
    out = []
    for c in candidates:
        w_up = arr[(arr[:, 0] >= c - 0.02) & (arr[:, 0] <= c + 0.12)]
        if w_up.size == 0:
            out.append(RecoilResult(0.0, 0.0, 0.0))
            continue
        k = int(np.argmin(w_up[:, 1]))                   # most negative vy = fastest upward
        up = max(0.0, -float(w_up[k, 1]))
        t_up = float(w_up[k, 0])
        side = abs(float(w_up[k, 2]))
        m_pre = (arr[:, 0] >= c - 0.14) & (arr[:, 0] < c - 0.01)
        m_post = (arr[:, 0] >= c - 0.01) & (arr[:, 0] <= c + 0.16)
        pre = float(speed[m_pre].mean()) if m_pre.any() else 0.0
        post = float(speed[m_post].mean()) if m_post.any() else 0.0
        b_after = arr[(arr[:, 0] >= c - 0.03) & (arr[:, 0] <= c + 0.09), 3]
        flash = float(b_after.max() - np.median(arr[m_pre, 3])) if (b_after.size and m_pre.any()) else 0.0
        # the jump must be mostly vertical (rules out sideways swings between targets)
        if abs(w_up[k, 2]) > 1.2 * up:
            up *= 0.3
        w_dn = arr[(arr[:, 0] > t_up) & (arr[:, 0] <= c + 0.35)]
        down = max(0.0, float(w_dn[:, 1].max())) if w_dn.size else 0.0
        score = min(up, 2.0 * down) / noise
        out.append(RecoilResult(score, up, down, side, pre, post, flash, t_up - c))
    return out


def recoil_accept(results: List[RecoilResult], strictness: float = 0.5) -> List[bool]:
    """Decide which candidates are shots. strictness 0..1."""
    if not results:
        return []
    scores = np.array([r.score for r in results])
    ups = np.array([r.up for r in results])
    half = max(1, len(scores) // 2)
    ref = float(np.median(np.sort(scores)[::-1][:half]))  # typical score of the clear shots
    ref_up = float(np.median(np.sort(ups)[::-1][:half]))  # typical muzzle-flip speed in this run
    thr = max(2.0 + 4.0 * strictness, (0.15 + 0.3 * strictness) * ref)
    up_thr = max(0.25, (0.27 + 0.3 * strictness) * ref_up)
    return [r.score >= thr and r.up >= up_thr for r in results]


# ---------------------------------------------------------------------------
# Movement tracking (top-down)
# ---------------------------------------------------------------------------
def _make_tracker():
    if hasattr(cv2, "TrackerCSRT_create") and hasattr(cv2, "TrackerCSRT_Params"):
        prm = cv2.TrackerCSRT_Params()
        prm.number_of_scales = 17      # default 33; half the scale search is plenty at 30 fps
        return cv2.TrackerCSRT_create(prm)
    for name in ("TrackerCSRT_create", "TrackerKCF_create", "TrackerMIL_create"):
        if hasattr(cv2, name):
            return getattr(cv2, name)()
    legacy = getattr(cv2, "legacy", None)
    if legacy is not None and hasattr(legacy, "TrackerCSRT_create"):
        return legacy.TrackerCSRT_create()
    raise RuntimeError(_tr("No OpenCV tracker available (install opencv-contrib-python)"))


TRACK_WIDTH = 640     # tracking resolution (px wide)
TRACK_FPS = 30        # positions per second – plenty for a movement trace


def track_shooter(path: str, t_start: float, t_end: float, roi: Tuple[float, float, float, float],
                  progress: ProgressCb = None) -> List[Tuple[float, float, float]]:
    """Follow the shooter from a box drawn at t_start. roi is normalized (x, y, w, h)."""
    info = probe(path)
    fps = min(info.fps, TRACK_FPS)
    frames = iter_frames(path, t_start, t_end, width=TRACK_WIDTH, fps=fps if info.fps > TRACK_FPS + 1 else None,
                         src_fps=info.fps)
    try:
        t, small = next(frames)
    except StopIteration:
        return []
    sh, sw = small.shape[:2]
    box = (int(roi[0] * sw), int(roi[1] * sh), max(4, int(roi[2] * sw)), max(4, int(roi[3] * sh)))
    tr = _make_tracker()
    tr.init(small, box)
    pts = [(t, roi[0] + roi[2] / 2, roi[1] + roi[3] / 2)]
    fails = 0
    total = max(1e-6, t_end - t_start)
    for n, (t, small) in enumerate(frames):
        ok, b = tr.update(small)
        if ok:
            fails = 0
            x, y, bw, bh = b
            pts.append((t, (x + bw / 2) / sw, (y + bh / 2) / sh))
        else:
            fails += 1
            if fails > int(fps):  # lost for a second -> stop, user can re-draw the box
                break
        if n % 15 == 0:
            _p(progress, (t - t_start) / total, _tr("Tracking shooter"))
    frames.close()
    return smooth_trace(pts, 3)


def smooth_trace(pts, win: int = 5):
    if len(pts) < win:
        return pts
    a = np.array(pts, dtype=float)
    k = np.ones(win) / win
    xs = np.convolve(np.pad(a[:, 1], win // 2, mode="edge"), k, mode="valid")
    ys = np.convolve(np.pad(a[:, 2], win // 2, mode="edge"), k, mode="valid")
    return [(float(t), float(x), float(y)) for t, x, y in zip(a[:, 0], xs, ys)]
