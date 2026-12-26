"""Line up two videos of the same bay (ghost overlay): the bay must match exactly, only the
people may differ.

Each run is filmed separately, so the camera/drone is never in quite the same place: position,
height, rotation, and it drifts during the run. For each video:

  1. stabilise it on itself: fixed points on the ground are followed frame to frame and a robust
     fit (RANSAC) ignores the moving people -> a transform per frame onto its own first frame,
  2. build an empty-bay picture: the median of the stabilised frames (people removed).

Then the two empty bays are matched on fixed features (SIFT + RANSAC homography). Per output
frame the two are combined, so video 2's frame is warped exactly onto video 1's bay:
      H(t1, t2) = A1(t1)^-1 · C · A2(t2)
All transforms work in normalised coordinates (0..1), so they apply at any output size.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .i18n import tr as _tr
from .media import iter_frames, probe

WORK_W = 960
FPS = 4.0


@dataclass
class Stabilised:
    times: np.ndarray            # (n,)
    mats: np.ndarray             # (n, 3, 3) normalised: frame(t) -> reference frame
    background: np.ndarray       # empty-bay picture (BGR, WORK_W wide)


@dataclass
class Alignment:
    s1: Stabilised
    s2: Stabilised
    cross: np.ndarray            # 3x3 normalised: video 2 reference -> video 1 reference
    inliers: int
    residual_px: float           # how well the empty bays match after alignment (1080p pixels)

    def at(self, t1: float, t2: float) -> np.ndarray:
        """3x3 normalised transform: a point in video 2's frame at t2 -> video 1's frame at t1."""
        a1 = self.s1.mats[int(np.argmin(np.abs(self.s1.times - t1)))]
        a2 = self.s2.mats[int(np.argmin(np.abs(self.s2.times - t2)))]
        return np.linalg.inv(a1) @ self.cross @ a2

    def warp(self, frame2: np.ndarray, t1: float, t2: float, size: Tuple[int, int]) -> np.ndarray:
        """Video 2's frame warped onto video 1's bay, at output size (w, h)."""
        w, h = size
        s = np.diag([w, h, 1.0])
        hp = s @ self.at(t1, t2) @ np.linalg.inv(s)
        src = frame2 if frame2.shape[1] == w and frame2.shape[0] == h else \
            cv2.resize(frame2, (w, h), interpolation=cv2.INTER_AREA)
        return cv2.warpPerspective(src, hp, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def empty_bay2(self, t1: float, size: Tuple[int, int]) -> np.ndarray:
        """Video 2's bay with nobody in it, laid where warp() lays video 2's frame."""
        w, h = size
        s = np.diag([w, h, 1.0])
        a1 = self.s1.mats[int(np.argmin(np.abs(self.s1.times - t1)))]
        hp = s @ np.linalg.inv(a1) @ self.cross @ np.linalg.inv(s)
        bay = cv2.resize(self.s2.background, (w, h), interpolation=cv2.INTER_LINEAR)
        return cv2.warpPerspective(bay, hp, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def map_point(self, x: float, y: float, t1: float, t2: float) -> Tuple[float, float]:
        p = self.at(t1, t2) @ np.array([x, y, 1.0])
        return float(p[0] / p[2]), float(p[1] / p[2])


def _norm(m: np.ndarray, w: int, h: int) -> np.ndarray:
    s = np.diag([w, h, 1.0])
    return np.linalg.inv(s) @ m @ s


def stabilise(path: str, progress: Optional[Callable[[float, str], None]] = None) -> Stabilised:
    info = probe(path)
    frames, times = [], []
    for t, f in iter_frames(path, 0.0, info.duration, width=WORK_W, fps=min(FPS, info.fps), src_fps=info.fps):
        frames.append(f)
        times.append(t)
        if progress and len(frames) % 10 == 0:
            progress(min(0.9, t / max(1e-6, info.duration)), _tr("Reading video"))
    if not frames:
        raise ValueError(_tr("Couldn't read {0}", path))
    h, w = frames[0].shape[:2]
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    mats = [np.eye(3)]
    acc = np.eye(3)
    for a, b in zip(grays, grays[1:]):
        step = np.eye(3)                     # b -> a
        p0 = cv2.goodFeaturesToTrack(b, maxCorners=600, qualityLevel=0.01, minDistance=10)
        if p0 is not None and len(p0) >= 20:
            p1, st, _ = cv2.calcOpticalFlowPyrLK(b, a, p0, None, winSize=(21, 21), maxLevel=3)
            ok = st.ravel() == 1
            if ok.sum() >= 15:
                m, inl = cv2.estimateAffinePartial2D(p0[ok], p1[ok], method=cv2.RANSAC,
                                                     ransacReprojThreshold=1.5, maxIters=1000)
                if m is not None and inl is not None and inl.sum() >= max(12, 0.4 * ok.sum()):
                    step[:2] = m
        acc = acc @ step                     # frame k -> frame 0
        mats.append(acc.copy())
    # empty bay: median of stabilised frames
    pick = np.linspace(0, len(frames) - 1, min(41, len(frames))).astype(int)
    stack = np.stack([cv2.warpPerspective(frames[k], mats[k], (w, h), borderMode=cv2.BORDER_REPLICATE)
                      for k in pick])
    bg = np.median(stack, axis=0).astype(np.uint8)
    return Stabilised(np.array(times), np.stack([_norm(m, w, h) for m in mats]), bg)


def match_bays(bg1: np.ndarray, bg2: np.ndarray) -> Tuple[np.ndarray, int, float]:
    """Homography (normalised) from bay 2 onto bay 1, inlier count, residual in 1080p pixels."""
    h, w = bg1.shape[:2]
    g1, g2 = cv2.cvtColor(bg1, cv2.COLOR_BGR2GRAY), cv2.cvtColor(bg2, cv2.COLOR_BGR2GRAY)
    sift = cv2.SIFT_create(nfeatures=4000)
    k1, d1 = sift.detectAndCompute(g1, None)
    k2, d2 = sift.detectAndCompute(g2, None)
    if d1 is None or d2 is None or len(k1) < 20 or len(k2) < 20:
        raise ValueError(_tr("too few features in the bay"))
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(d2, d1, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 15:
        raise ValueError(_tr("the two bays don't match"))
    src = np.float32([k2[m.queryIdx].pt for m in good])
    dst = np.float32([k1[m.trainIdx].pt for m in good])
    hm, inl = cv2.findHomography(src, dst, cv2.RANSAC, 3.0, maxIters=5000, confidence=0.999)
    if hm is None or inl is None or inl.sum() < 15:
        raise ValueError(_tr("the two bays don't match"))
    # residual: how far matched bay points land from each other after alignment
    pts = cv2.perspectiveTransform(src[inl.ravel() == 1].reshape(-1, 1, 2), hm).reshape(-1, 2)
    res = float(np.median(np.linalg.norm(pts - dst[inl.ravel() == 1], axis=1))) * (1080.0 / h)
    return _norm(hm, w, h), int(inl.sum()), res


_cache: Dict[Tuple[str, str], Alignment] = {}
_lock = threading.Lock()


def cached(path1: str, path2: str) -> Optional[Alignment]:
    with _lock:
        return _cache.get((path1, path2))


def align(path1: str, path2: str, progress: Optional[Callable[[float, str], None]] = None) -> Alignment:
    hit = cached(path1, path2)
    if hit is not None:
        return hit

    def sub(a, b, label):
        return (lambda v, m="": progress(a + (b - a) * v, f"{label}: {m}" if m else label)) if progress else None
    s1 = stabilise(path1, sub(0.0, 0.45, "Steadying video 1"))
    s2 = stabilise(path2, sub(0.45, 0.9, "Steadying video 2"))
    if progress:
        progress(0.92, _tr("Matching the two bays"))
    cross, n, res = match_bays(s1.background, s2.background)
    al = Alignment(s1, s2, cross, n, res)
    with _lock:
        _cache[(path1, path2)] = al
    return al
