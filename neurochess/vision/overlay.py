"""Draw the gaze overlay onto a BGR webcam frame (iris dots + direction readout)."""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from ..schema import GazeSample


def draw_overlay(frame_bgr: np.ndarray, gaze: GazeSample, landmarks_px: Optional[np.ndarray] = None) -> np.ndarray:
    h, w = frame_bgr.shape[:2]
    if gaze.face_found:
        for iris in (gaze.left_iris, gaze.right_iris):
            if iris is not None:
                cv2.circle(frame_bgr, (int(iris[0]), int(iris[1])), 3, (0, 255, 0), -1)
                cv2.circle(frame_bgr, (int(iris[0]), int(iris[1])), 7, (0, 200, 0), 1)
        if gaze.blink:
            cv2.putText(frame_bgr, "blink", (10, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        else:
            cv2.putText(frame_bgr, f"{gaze.h_dir} / {gaze.v_dir}", (10, h - 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            if gaze.h_ratio is not None:
                cv2.putText(frame_bgr, f"h={gaze.h_ratio:.2f} v={gaze.v_ratio:.2f}", (10, 24),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)
    else:
        cv2.putText(frame_bgr, "no face", (10, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
    return frame_bgr
