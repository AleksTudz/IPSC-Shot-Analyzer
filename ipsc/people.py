"""AI person detection (YOLOX-nano, Apache-2.0, run by OpenCV – no extra libraries) and
detection-based shooter tracking for top-down / side-by-side footage."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

import cv2
import numpy as np

from .media import iter_frames, probe

MODEL_PATH = Path(__file__).resolve().parent / "ai_models" / "yolox_nano.onnx"
INPUT = 416
# The nano model all but fails from straight above. The small one, given a close crop, knows a
# person from their shadow there, which is what follow.py asks of it.
CLOSE_MODEL = Path(__file__).resolve().parent / "ai_models" / "yolox_s.onnx"
Box = Tuple[float, float, float, float]          # x, y, w, h (pixels or normalized, see function)
ProgressCb = Optional[Callable[[float, str], None]]


def available() -> bool:
    return MODEL_PATH.exists()


class PersonDetector:
    def __init__(self, score_thr: float = 0.3, model: Path = MODEL_PATH, size: int = INPUT):
        self.net = cv2.dnn.readNetFromONNX(str(model))
        self.thr = score_thr
        self.size = size
        grids, strides = [], []
        for st in (8, 16, 32):
            g = size // st
            xv, yv = np.meshgrid(np.arange(g), np.arange(g))
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            strides.append(np.full((g * g, 1), st))
        self.grids = np.concatenate(grids).astype(np.float32)
        self.strides = np.concatenate(strides).astype(np.float32)

    def detect(self, img: np.ndarray) -> List[Tuple[Box, float]]:
        """People in a BGR image: [((x, y, w, h) in pixels, score)]."""
        h, w = img.shape[:2]
        n = self.size
        r = min(n / h, n / w)
        pad = np.full((n, n, 3), 114, np.uint8)
        pad[:int(h * r), :int(w * r)] = cv2.resize(img, (int(w * r), int(h * r)),
                                                  interpolation=cv2.INTER_CUBIC if r > 1 else cv2.INTER_AREA)
        self.net.setInput(pad.transpose(2, 0, 1)[None].astype(np.float32))
        out = self.net.forward()[0]
        xy = (out[:, :2] + self.grids) * self.strides
        wh = np.exp(np.clip(out[:, 2:4], -10, 10)) * self.strides
        score = out[:, 4] * out[:, 5]                       # objectness × "person" class
        keep = score > self.thr
        if not keep.any():
            return []
        xy, wh, sc = xy[keep] / r, wh[keep] / r, score[keep]
        boxes = [[float(x - bw / 2), float(y - bh / 2), float(bw), float(bh)] for (x, y), (bw, bh) in zip(xy, wh)]
        idx = np.array(cv2.dnn.NMSBoxes(boxes, sc.tolist(), self.thr, 0.45)).flatten()
        return [(tuple(boxes[i]), float(sc[i])) for i in idx]


_detector: Optional[PersonDetector] = None


def detector() -> PersonDetector:
    global _detector
    if _detector is None:
        _detector = PersonDetector()
    return _detector


_close: Optional[PersonDetector] = None


def close_detector() -> Optional[PersonDetector]:
    """The detector for a close crop of one person, or None if it is not in this build."""
    global _close
    if _close is None and CLOSE_MODEL.exists():
        _close = PersonDetector(0.2, CLOSE_MODEL, 640)
    return _close


def another_detector() -> Optional[PersonDetector]:
    """A second one, for a second thread."""
    return PersonDetector(0.2, CLOSE_MODEL, 640) if CLOSE_MODEL.exists() else None


def _norm(b: Box, w: int, h: int) -> Box:
    return b[0] / w, b[1] / h, b[2] / w, b[3] / h


def people_at(path: str, t: float, width: int = 960) -> List[Box]:
    """Normalized boxes of everyone visible at time t."""
    for _, f in iter_frames(path, t, t + 0.2, width=width):
        h, w = f.shape[:2]
        return [_norm(b, w, h) for b, _ in detector().detect(f)]
    return []


def _iou(a: Box, b: Box) -> float:
    ax1, ay1, ax2, ay2 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx1, by1, bx2, by2 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0.0, min(ax2, bx2) - max(ax1, bx1)), max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    return inter / max(1e-9, a[2] * a[3] + b[2] * b[3] - inter)


def _appearance(img: np.ndarray, b: Box) -> Optional[np.ndarray]:
    """Colour signature of a person (hue/saturation histogram of the box, inner part)."""
    h, w = img.shape[:2]
    x, y, bw, bh = b[0] * w, b[1] * h, b[2] * w, b[3] * h
    x0, x1 = int(x + bw * 0.2), int(x + bw * 0.8)
    y0, y1 = int(y + bh * 0.1), int(y + bh * 0.9)
    crop = img[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
    if crop.size < 30:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    return cv2.normalize(hist, hist).flatten()


def _centre(b: Box) -> Tuple[float, float]:
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def pick_box(boxes: List[Box], point: Optional[Tuple[float, float]] = None, seed: Optional[Box] = None) -> Optional[Box]:
    """The person under a clicked point / overlapping a drawn box (normalized coords)."""
    if not boxes:
        return None
    if seed is not None:
        best = max(boxes, key=lambda b: _iou(b, seed))
        if _iou(best, seed) > 0.15:
            return best
        point = _centre(seed)
    if point is not None:
        inside = [b for b in boxes if b[0] <= point[0] <= b[0] + b[2] and b[1] <= point[1] <= b[1] + b[3]]
        pool = inside or boxes
        best = min(pool, key=lambda b: np.hypot(_centre(b)[0] - point[0], _centre(b)[1] - point[1]))
        if inside or np.hypot(_centre(best)[0] - point[0], _centre(best)[1] - point[1]) < 0.08:
            return best
    return None


def auto_pick_shooter(path: str, t_beep: float, look: float = 2.0) -> Optional[Box]:
    """Guess the shooter: the person who moves most in the first seconds after the beep
    (ties → closest to the picture centre). Returns the shooter's box at the beep."""
    start = people_at(path, t_beep)
    later = people_at(path, t_beep + look)
    if not start:
        return None
    if not later:
        return min(start, key=lambda b: np.hypot(_centre(b)[0] - 0.5, _centre(b)[1] - 0.5))

    def moved(b):
        c = _centre(b)
        d = min(np.hypot(_centre(o)[0] - c[0], _centre(o)[1] - c[1]) for o in later)
        size = max(b[2], b[3])
        # moved less than its own size → probably someone else; take the biggest mover that's still tracked
        return d if d < 6 * size else 0.0
    scores = [(moved(b), -np.hypot(_centre(b)[0] - 0.5, _centre(b)[1] - 0.5), b) for b in start]
    scores.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return scores[0][2]


def track_person(path: str, t_start: float, t_end: float, seed: Box, progress: ProgressCb = None,
                 fps: float = 15.0, width: int = 960, max_gap: float = 4.0,
                 sizes: Optional[List[float]] = None) -> Optional[List[Tuple[float, float, float]]]:
    """Follow one person by re-detecting everyone every frame and keeping the one that continues
    the path. Survives short occlusions (walls, barrels, other people). Returns None if no person
    matches the seed box, so the caller can fall back to the classic tracker."""
    info = probe(path)
    det = detector()
    pts: List[Tuple[float, float, float]] = []
    cur: Optional[Box] = None
    look = None          # running colour signature of the shooter
    vel = (0.0, 0.0)
    last_t = None
    total = max(1e-6, t_end - t_start)
    use_fps = fps if info.fps > fps + 1 else None
    for n, (t, f) in enumerate(iter_frames(path, t_start, t_end, width=width, fps=use_fps, src_fps=info.fps)):
        h, w = f.shape[:2]
        boxes = [_norm(b, w, h) for b, _ in det.detect(f)]
        if cur is None:
            cur = pick_box(boxes, seed=seed)
            if cur is None:
                return None
            look = _appearance(f, cur)
            last_t = t
            pts.append((t, *_centre(cur)))
            if sizes is not None:
                sizes.append(max(cur[3], cur[2] * w / h))
            continue
        dt = t - last_t
        cx, cy = _centre(cur)
        px, py = cx + vel[0] * dt, cy + vel[1] * dt                       # where we expect them now
        size = max(cur[2], cur[3])
        gate = max(0.06, 1.2 * size) * (1 + dt)                          # grows while they're hidden
        best, best_cost = None, 1e9
        for b in boxes:
            bx, by = _centre(b)
            dist = np.hypot(bx - px, by - py) / gate
            if dist > 1.0:
                continue
            scale = abs(np.log(max(b[2] * b[3], 1e-9) / max(cur[2] * cur[3], 1e-9)))
            cost = dist + 0.3 * scale + 0.5 * (1 - _iou(b, (px - cur[2] / 2, py - cur[3] / 2, cur[2], cur[3])))
            if look is not None:
                app = _appearance(f, b)
                if app is not None:
                    diff = cv2.compareHist(look.astype(np.float32), app.astype(np.float32),
                                           cv2.HISTCMP_BHATTACHARYYA)
                    cost += 1.5 * diff                     # different clothes → someone else
                    if diff > 0.6 and dist > 0.35:
                        continue
            if cost < best_cost:
                best, best_cost = b, cost
        if best is not None:
            bx, by = _centre(best)
            if dt > 0:
                k = 0.5
                vel = (k * (bx - cx) / dt + (1 - k) * vel[0], k * (by - cy) / dt + (1 - k) * vel[1])
            cur, last_t = best, t
            pts.append((t, bx, by))
            if sizes is not None:
                sizes.append(max(best[3], best[2] * w / h))    # shooter's size, in frame heights
            app = _appearance(f, best)
            if app is not None and look is not None:
                look = 0.9 * look + 0.1 * app
        elif t - last_t > max_gap:
            break
        if progress and n % 10 == 0:
            progress((t - t_start) / total, "Tracking shooter (AI)")
    return _fill_gaps(pts)


def _fill_gaps(pts, max_fill: float = 4.0, step: float = 1 / 15):
    """Linear interpolation across short occlusions so the trace is continuous."""
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        gap = b[0] - a[0]
        if step * 1.5 < gap <= max_fill:
            k = int(gap / step)
            for i in range(1, k):
                u = i / k
                out.append((a[0] + gap * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u))
        out.append(b)
    return out
