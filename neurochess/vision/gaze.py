"""Gaze estimation.

Two pieces:
  * `estimate_gaze(landmarks_px, w, h, ...)` — PURE numpy math (no mediapipe/camera),
    unit-testable on synthetic landmark arrays. Turns 478 pixel landmarks into a
    GazeSample (h/v ratio, discrete direction, EAR/blink, iris centers).
  * `GazeEstimator` — wraps the MediaPipe Tasks FaceLandmarker (VIDEO mode), created
    and used on ONE thread (the camera thread). Returns (GazeSample, landmarks_px|None).
  * `summarize_gaze(samples)` — aggregate samples in a move's think window.

Coordinates: math runs on the (already mirrored) frame, so h_ratio 0 = user-left,
1 = user-right; v_ratio 0 = up, 1 = down.
"""
from __future__ import annotations

from collections import Counter
from typing import Optional

import numpy as np

from .. import config
from ..schema import GazeSample, GazeSummary
from .landmarks import EYES, NUM_LANDMARKS


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def _eye_metrics(lm: np.ndarray, eye: dict) -> tuple[float, float, float, np.ndarray]:
    """Return (h_ratio, v_ratio, ear, iris_center_px) for one eye."""
    iris = lm[eye["iris"]].mean(axis=0)        # (2,) pixel center
    outer = lm[eye["outer"]]
    inner = lm[eye["inner"]]
    top = lm[eye["top"]]
    bottom = lm[eye["bottom"]]

    # horizontal: position of iris between the two corners (order-independent)
    x_lo, x_hi = sorted((float(outer[0]), float(inner[0])))
    span_x = max(1e-6, x_hi - x_lo)
    h = _clamp01((float(iris[0]) - x_lo) / span_x)

    # vertical: position of iris between top and bottom lid
    y_lo, y_hi = sorted((float(top[1]), float(bottom[1])))
    span_y = max(1e-6, y_hi - y_lo)
    v = _clamp01((float(iris[1]) - y_lo) / span_y)

    # eye-aspect-ratio: lid opening / eye width
    width = float(np.hypot(*(outer - inner)))
    height = float(np.hypot(*(top - bottom)))
    ear = height / max(1e-6, width)
    return h, v, ear, iris


def estimate_gaze(
    landmarks_px: np.ndarray,
    w: int,
    h: int,
    ear_thresh: float = config.EAR_BLINK_THRESHOLD,
) -> GazeSample:
    """Pure-math gaze from pixel landmarks. `t_mono`/`t_iso` are filled by the caller."""
    lm = np.asarray(landmarks_px, dtype=float)
    if lm.shape[0] < NUM_LANDMARKS:
        return GazeSample(t_mono=0.0, t_iso="", face_found=False)

    hs, vs, ears, iris_centers = [], [], [], []
    for eye in EYES:
        eh, ev, eear, ic = _eye_metrics(lm, eye)
        hs.append(eh)
        vs.append(ev)
        ears.append(eear)
        iris_centers.append(ic)

    mean_ear = float(np.mean(ears))
    blink = mean_ear < ear_thresh

    # if blinking, ratios are unreliable -> report face but no direction
    if blink:
        return GazeSample(
            t_mono=0.0, t_iso="", face_found=True,
            ear=mean_ear, blink=True, h_dir="none", v_dir="none",
            left_iris=[float(iris_centers[0][0]), float(iris_centers[0][1])],
            right_iris=[float(iris_centers[1][0]), float(iris_centers[1][1])],
        )

    h_ratio = float(np.mean(hs))
    v_ratio = float(np.mean(vs))

    h_dir = "left" if h_ratio < config.H_LEFT_MAX else "right" if h_ratio > config.H_RIGHT_MIN else "center"
    v_dir = "up" if v_ratio < config.V_UP_MAX else "down" if v_ratio > config.V_DOWN_MIN else "center"

    return GazeSample(
        t_mono=0.0, t_iso="", face_found=True,
        h_ratio=h_ratio, v_ratio=v_ratio, h_dir=h_dir, v_dir=v_dir,
        ear=mean_ear, blink=False,
        left_iris=[float(iris_centers[0][0]), float(iris_centers[0][1])],
        right_iris=[float(iris_centers[1][0]), float(iris_centers[1][1])],
    )


def summarize_gaze(samples: list[dict]) -> Optional[GazeSummary]:
    """Aggregate gaze sample dicts (as logged) over a move's think window."""
    if not samples:
        return None
    n = len(samples)
    faces = [s for s in samples if s.get("face_found")]
    face_fraction = len(faces) / n
    blink_count = sum(1 for s in samples if s.get("blink"))
    hv = [s for s in faces if not s.get("blink") and s.get("h_ratio") is not None]
    mean_h = float(np.mean([s["h_ratio"] for s in hv])) if hv else None
    mean_v = float(np.mean([s["v_ratio"] for s in hv])) if hv else None

    h_dirs = Counter(s.get("h_dir", "none") for s in hv) if hv else Counter()
    v_dirs = Counter(s.get("v_dir", "none") for s in hv) if hv else Counter()
    dom_h = h_dirs.most_common(1)[0][0] if h_dirs else "none"
    dom_v = v_dirs.most_common(1)[0][0] if v_dirs else "none"

    dwell: dict[str, float] = {}
    if hv:
        combo = Counter(f'{s.get("h_dir","none")}-{s.get("v_dir","none")}' for s in hv)
        dwell = {k: round(c / len(hv), 3) for k, c in combo.items()}

    return GazeSummary(
        n_samples=n, face_fraction=round(face_fraction, 3), blink_count=blink_count,
        mean_h=None if mean_h is None else round(mean_h, 4),
        mean_v=None if mean_v is None else round(mean_v, 4),
        dominant_h_dir=dom_h, dominant_v_dir=dom_v, dwell=dwell,
    )


class GazeEstimator:
    """Owns a MediaPipe Tasks FaceLandmarker. Create + use on a SINGLE thread."""

    def __init__(self, model_path: str):
        # imported here so unit tests of estimate_gaze() don't need mediapipe
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceLandmarker, FaceLandmarkerOptions, RunningMode,
        )
        self._mp = mp
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_path),
            running_mode=RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            output_face_blendshapes=False,
        )
        self._landmarker = FaceLandmarker.create_from_options(options)

    def process(self, frame_rgb: np.ndarray, ts_ms: int) -> tuple[GazeSample, Optional[np.ndarray]]:
        """frame_rgb: HxWx3 uint8 RGB (already mirrored). ts_ms: monotonic-ish ms, must increase."""
        h, w = frame_rgb.shape[:2]
        mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame_rgb))
        res = self._landmarker.detect_for_video(mp_img, int(ts_ms))
        if not res.face_landmarks:
            return GazeSample(t_mono=0.0, t_iso="", face_found=False), None
        lms = res.face_landmarks[0]
        pts = np.array([[p.x * w, p.y * h] for p in lms], dtype=float)
        return estimate_gaze(pts, w, h), pts

    def close(self) -> None:
        try:
            self._landmarker.close()
        except Exception:
            pass
