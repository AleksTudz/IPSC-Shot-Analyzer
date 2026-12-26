"""Shot classifier that learns from the user's corrected stages.

Every loud bang after the beep gets a feature vector (sound shape + gun recoil in HUD mode, or
image motion in the other modes). When the user has corrected a stage, each bang is labelled
"shot" (it is in the final shot list) or "not a shot" (it was deleted / ignored), and stored.
A small logistic-regression model is trained on all stored examples – locally, in milliseconds,
with no extra libraries – and used to decide which bangs are shots on new videos.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import signal

from .i18n import tr as _tr
from . import detect
from .media import AUDIO_SR

AUDIO_FEATURES = ["rel_peak", "rise", "decay", "low", "mid", "high", "air", "centroid", "flatness_tail",
                  "gap_prev", "gap_next"]
# gun movement at each bang, measured in the video (only learned from stages you corrected by hand,
# where it is known which bangs really were your shots)
GUN_FEATURES = ["gun_side", "gun_pre", "gun_post", "gun_post_vs_pre", "gun_flash", "gun_lag"]
HUD_FEATURES = AUDIO_FEATURES + ["recoil_score", "recoil_up", "recoil_down"] + GUN_FEATURES
OTHER_FEATURES = AUDIO_FEATURES + ["visual"]
MIN_STAGES, MIN_POS, MIN_NEG = 2, 20, 5
SHOOTER_WEIGHT = 4.0  # a shooter's own corrected stages count this much more in their personal model
MATCH_TOL = 0.015   # a bang within 15 ms of a final shot is that shot


def shooter_key(sh) -> str:
    """Who a stage belongs to (same rule as the saved-shooter list)."""
    name = f"{getattr(sh, 'first_name', '').strip()} {getattr(sh, 'last_name', '').strip()}".strip()
    return name.casefold()


def family(mode: str) -> str:
    return "hud" if mode == "hud" else "other"


def family_for_camera(camera: str) -> str:
    """Which set of features applies to this kind of footage (see models.camera_of)."""
    return "hud" if camera == "hud" else "other"


def feature_names(fam: str) -> List[str]:
    return HUD_FEATURES if fam == "hud" else OTHER_FEATURES


# ---------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------
def audio_features(audio: np.ndarray, times: Sequence[float], beep: float, sr: int = AUDIO_SR) -> np.ndarray:
    """Sound-shape features for each bang time."""
    hp, db = detect._db_envelope(audio, sr)
    ms0 = int((beep + 0.1) * 1000)
    ref = float(np.percentile(db[ms0:], 99.7)) if len(db) > ms0 + 50 else float(db.max())
    times = list(times)
    rows = []
    for k, t in enumerate(times):
        m = int(t * 1000)
        if m < 12 or m + 160 >= len(db):
            rows.append([0.0] * len(AUDIO_FEATURES))
            continue
        peak = float(db[m:m + 12].max())
        before = float(db[m - 12:m - 2].min())
        pk_i = m + int(np.argmax(db[m:m + 12]))
        below = np.where(db[pk_i:pk_i + 150] < peak - 20)[0]
        decay = float(below[0]) if below.size else 150.0
        # spectrum of the first ~40 ms
        a0 = int(t * sr)
        seg = audio[a0:a0 + 1024] * np.hanning(1024)
        spec = np.abs(np.fft.rfft(seg)) ** 2 + 1e-12
        f = np.fft.rfftfreq(1024, 1 / sr)
        tot = spec.sum()
        bands = [spec[(f >= lo) & (f < hi)].sum() / tot for lo, hi in ((0, 500), (500, 2000), (2000, 5000),
                                                                         (5000, sr / 2))]
        centroid = float((f * spec).sum() / tot) / 1000.0
        # ringing (steel) shows up as a tonal tail 30-150 ms after the hit
        tail = audio[a0 + int(0.03 * sr):a0 + int(0.15 * sr)]
        if tail.size > 256:
            _, ps = signal.welch(tail, sr, nperseg=256)
            flat = float(np.exp(np.mean(np.log(ps + 1e-15))) / (np.mean(ps) + 1e-15))
        else:
            flat = 1.0
        gp = t - times[k - 1] if k > 0 else 2.0
        gn = times[k + 1] - t if k + 1 < len(times) else 2.0
        rows.append([peak - ref, peak - before, decay / 100.0] + [float(np.log10(b + 1e-6)) for b in bands] +
                    [centroid, flat, float(np.log10(min(max(gp, 0.0), 2.0) + 1e-3)), float(np.log10(min(max(gn, 0.0), 2.0) + 1e-3))])
    return np.array(rows, dtype=np.float64).reshape(len(times), len(AUDIO_FEATURES))


def candidate_bangs(audio: np.ndarray, beep: float, stop: Optional[float], min_split: float) -> List[float]:
    """Generous bang list for the model to judge (finds quieter shots than the rule-based default)."""
    wide = detect.detect_shots(audio, beep, stop, detect.ShotParams(sensitivity=0.8, min_split=min_split))
    # high-band pass finds shots hidden under steel ringing / reverb; merge the two lists
    hf = detect.detect_shots(audio, beep, stop, detect.ShotParams(sensitivity=0.8, min_split=min_split,
                                                                  highpass_hz=2500))
    out = sorted(wide)
    for t in hf:
        if all(abs(t - c) > 0.03 for c in out):
            out.append(t)
    return sorted(out)


def stage_features(fam: str, audio: np.ndarray, video: str, times: List[float], beep: float,
                   gun_roi=None, progress=None) -> np.ndarray:
    if not times:
        return np.zeros((0, len(feature_names(fam))))
    af = audio_features(audio, times, beep)
    if fam == "hud":
        rr = detect.recoil_check(video, times, gun_roi, progress=progress)
        extra = np.array([[np.log1p(r.score), r.up, r.down, r.side, r.pre, r.post,
                           float(np.log((r.post + 0.05) / (r.pre + 0.05))), r.flash / 10.0,
                           float(np.clip(r.lag, -0.05, 0.15)) * 10] for r in rr])
    else:
        md = detect.compute_motion(video, max(0.0, beep), times[-1] + 0.3, progress=progress)
        extra = np.array(detect.visual_confidence(times, md)).reshape(-1, 1)
    return np.hstack([af, extra])


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------
@dataclass
class Model:
    names: List[str]
    mean: np.ndarray
    std: np.ndarray
    w: np.ndarray
    b: float

    def prob(self, X: np.ndarray) -> np.ndarray:
        z = ((X - self.mean) / self.std) @ self.w + self.b
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def train(X: np.ndarray, y: np.ndarray, names: List[str], l2: float = 5.0, iters: int = 3000,
          weights: Optional[np.ndarray] = None) -> Model:
    """Logistic regression. Missing values (features added after a stage was learned) are filled with
    the feature's average, so older stages keep counting."""
    X = np.array(X, dtype=np.float64)
    mean = np.nanmean(np.where(np.isnan(X).all(0), 0.0, X), axis=0) if X.size else np.zeros(X.shape[1])
    mean = np.where(np.isnan(mean), 0.0, mean)
    X = np.where(np.isnan(X), mean, X)
    std = X.std(0) + 1e-6
    Z = (X - mean) / std
    pos, neg = max(1, y.sum()), max(1, (1 - y).sum())
    sw = np.where(y == 1, len(y) / (2 * pos), len(y) / (2 * neg))   # balance shots vs non-shots
    if weights is not None:
        sw = sw * weights
    w = np.zeros(Z.shape[1])
    b = 0.0
    lr = 0.5
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w + b, -30, 30)))
        g = (p - y) * sw
        w -= lr * (Z.T @ g / len(y) + l2 * w / len(y))
        b -= lr * g.mean()
    return Model(names, mean, std, w, b)


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------
def data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = base / "IPSC Shot Analyzer"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Brain:
    """Stored examples + trained models: one general model per video type (HUD / other), plus a
    personal model per shooter that weights that shooter's own corrected stages higher."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_dir() / "shot_learning.json"
        self.stages: Dict[str, dict] = {}
        self.models: Dict[str, Model] = {}
        self._personal: Dict[Tuple[str, str], Optional[Model]] = {}
        if self.path.exists():
            try:
                self.stages = json.loads(self.path.read_text(encoding="utf8")).get("stages", {})
            except Exception:
                self.stages = {}
        for fam in ("hud", "other"):
            self._retrain(fam)

    # -- data ----------------------------------------------------------------
    @staticmethod
    def stage_key(video: str, beep: float) -> str:
        try:
            size = os.path.getsize(video)
        except OSError:
            size = 0
        return hashlib.sha1(f"{os.path.basename(video)}|{size}|{beep:.2f}".encode()).hexdigest()[:16]

    def add_stage(self, fam: str, key: str, X: np.ndarray, y: np.ndarray, shooter: str = "",
                  manual: bool = False):
        """Store (or replace) one stage's examples and retrain. The same key replaces the earlier
        version, so a stage corrected bit by bit is learned in its final state."""
        self.stages[key] = {"family": fam, "X": np.round(X, 5).tolist(), "y": y.astype(int).tolist(),
                            "shooter": shooter, "manual": bool(manual)}
        self._save()
        self._retrain(fam)

    def forget(self):
        self.stages, self.models, self._personal = {}, {}, {}
        self._save()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 2, "stages": self.stages}), encoding="utf8")
        tmp.replace(self.path)

    def _data(self, fam, shooter: str = ""):
        n = len(feature_names(fam))
        Xs, ys, ws = [], [], []
        for st in self.stages.values():
            if st["family"] == fam and st["X"]:
                X = np.array(st["X"], dtype=np.float64)
                if X.shape[1] < n:               # learned before newer features existed
                    X = np.hstack([X, np.full((len(X), n - X.shape[1]), np.nan)])
                Xs.append(X[:, :n])
                ys.append(np.array(st["y"]))
                own = bool(shooter) and st.get("shooter", "") == shooter
                ws.append(np.full(len(X), SHOOTER_WEIGHT if own else 1.0))
        if not Xs:
            return None, None, None
        return np.vstack(Xs), np.concatenate(ys).astype(float), np.concatenate(ws)

    def _retrain(self, fam):
        X, y, _ = self._data(fam)
        self.models.pop(fam, None)
        self._personal = {k: v for k, v in self._personal.items() if k[0] != fam}
        if X is None or not self.ready_counts(fam)[3]:
            return
        self.models[fam] = train(X, y, feature_names(fam))

    # -- status ----------------------------------------------------------------
    def ready_counts(self, fam, shooter: Optional[str] = None) -> Tuple[int, int, int, bool]:
        st = [s for s in self.stages.values()
              if s["family"] == fam and (shooter is None or s.get("shooter", "") == shooter)]
        pos = sum(sum(s["y"]) for s in st)
        neg = sum(len(s["y"]) - sum(s["y"]) for s in st)
        return len(st), pos, neg, len(st) >= MIN_STAGES and pos >= MIN_POS and neg >= MIN_NEG

    def shooter_stages(self, fam, shooter: str) -> int:
        return self.ready_counts(fam, shooter)[0] if shooter else 0

    def status(self, fam, shooter: str = "") -> str:
        n, pos, neg, ok = self.ready_counts(fam)
        kind = _tr("HUD") if fam == "hud" else _tr("top-down / side-by-side")
        if ok:
            msg = _tr("AI active for {0}: learned from {1} stage(s), {2} shots, {3} non-shots.", kind, n, pos, neg)
            k = self.shooter_stages(fam, shooter)
            if k:
                msg += _tr(" Personal model for this shooter: {0} of their stage(s).", k)
            return msg
        need = []
        if n < MIN_STAGES:
            need.append(_tr("{0} more stage(s)", MIN_STAGES - n))
        if neg < MIN_NEG:
            need.append(_tr("{0} more non-shot bang(s)", MIN_NEG - neg))
        if pos < MIN_POS:
            need.append(_tr("{0} more shots", MIN_POS - pos))
        return _tr("AI learning for {0}: {1} stage(s) so far – needs {2}.", kind, n, ', '.join(need))

    def model(self, fam, shooter: str = "") -> Optional[Model]:
        """The shooter's personal model when they have corrected stages of their own, else the general one."""
        general = self.models.get(fam)
        if general is None or not shooter or not self.shooter_stages(fam, shooter):
            return general
        key = (fam, shooter)
        if key not in self._personal:
            X, y, w = self._data(fam, shooter)
            self._personal[key] = train(X, y, feature_names(fam), weights=w)
        return self._personal[key]


def label_stage(candidates: List[float], final_shots: List[float]) -> Tuple[List[float], np.ndarray]:
    """Times to learn from + labels: every candidate (shot if it matches a final shot) and every final
    shot the detector missed entirely (shot)."""
    times, labels = [], []
    for c in candidates:
        times.append(c)
        labels.append(1 if any(abs(c - s) <= MATCH_TOL for s in final_shots) else 0)
    for s in final_shots:
        if not any(abs(c - s) <= MATCH_TOL for c in candidates):
            times.append(s)
            labels.append(1)
    order = np.argsort(times)
    return [times[i] for i in order], np.array([labels[i] for i in order])
