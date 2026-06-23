"""Webcam capture + gaze inference on a background QThread, wrapped as a SignalSource.

CameraThread owns the cv2.VideoCapture and the MediaPipe FaceLandmarker (both created
inside run(), on this thread). It emits:
  * frameReady(QImage)  -> the GUI preview
  * gazeReady(GazeSample) -> the GUI HUD and the recorder sink
  * status(str)         -> status bar messages

GazeSignalSource adapts it to the SignalSource contract so the recorder treats gaze
exactly like the future EEG source.
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .. import config
from ..clock import SessionClock
from ..recorder import Sample, SignalSource
from ..schema import GazeSample
from .gaze import GazeEstimator
from .overlay import draw_overlay


class CameraThread(QThread):
    frameReady = Signal(QImage)
    gazeReady = Signal(object)   # GazeSample
    status = Signal(str)

    def __init__(self, clock: SessionClock, model_path: str, index: int = config.CAMERA_INDEX):
        super().__init__()
        self.clock = clock
        self.model_path = model_path
        self.index = index
        self._stop = threading.Event()
        self._last_ts = -1

    def run(self) -> None:
        self._stop.clear()
        cap = cv2.VideoCapture(self.index)
        if not cap.isOpened():
            self.status.emit("Camera unavailable — gaze tracking off (chess still works)")
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAM_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAM_HEIGHT)
        cap.set(cv2.CAP_PROP_FPS, config.CAM_FPS)

        estimator: Optional[GazeEstimator] = None
        try:
            estimator = GazeEstimator(self.model_path)
            self.status.emit("Gaze tracking on")
        except Exception as exc:  # noqa: BLE001
            self.status.emit(f"Face model unavailable ({exc}); webcam preview only")

        read_fails = 0
        gaze_err_notified = False
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    read_fails += 1
                    if read_fails == 30:  # ~ sustained loss, not a one-off dropped frame
                        self.status.emit("Camera stopped delivering frames — gaze paused")
                    self.msleep(10)
                    continue
                read_fails = 0
                if config.MIRROR_PREVIEW:
                    frame = cv2.flip(frame, 1)

                stamp = self.clock.stamp()
                gaze = GazeSample(t_mono=stamp.t_mono, t_iso=stamp.t_iso, face_found=False)
                landmarks = None

                if estimator is not None:
                    ts_ms = int(stamp.t_mono * 1000)
                    if ts_ms <= self._last_ts:
                        ts_ms = self._last_ts + 1
                    self._last_ts = ts_ms
                    rgb_in = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    try:
                        g, landmarks = estimator.process(rgb_in, ts_ms)
                        g.t_mono, g.t_iso = stamp.t_mono, stamp.t_iso
                        gaze = g
                    except Exception as exc:  # noqa: BLE001 — keep streaming frames
                        if not gaze_err_notified:
                            gaze_err_notified = True
                            self.status.emit(f"Gaze inference error ({type(exc).__name__}); webcam only")

                draw_overlay(frame, gaze, landmarks)
                rgb_out = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w = rgb_out.shape[:2]
                img = QImage(rgb_out.data, w, h, 3 * w, QImage.Format_RGB888).copy()
                self.frameReady.emit(img)
                self.gazeReady.emit(gaze)
        finally:
            cap.release()
            if estimator is not None:
                estimator.close()

    def stop(self) -> None:
        self._stop.set()


class GazeSignalSource(SignalSource):
    """Adapts CameraThread to the SignalSource contract (the Emotiv-ready seam)."""
    name = "gaze"
    kind = "gaze"

    def __init__(self, model_path: str, index: int = config.CAMERA_INDEX):
        self.model_path = model_path
        self.index = index
        self.camera: Optional[CameraThread] = None
        self._sink: Optional[Callable[[Sample], None]] = None

    def start(self, clock: SessionClock, sink: Callable[[Sample], None]) -> None:
        self._sink = sink
        self.camera = CameraThread(clock, self.model_path, self.index)
        # DirectConnection (receiver is not a QObject) -> runs on the camera thread;
        # recorder.ingest is thread-safe, so this is the intended fast path.
        self.camera.gazeReady.connect(self._on_gaze)
        self.camera.start()

    def _on_gaze(self, gaze: GazeSample) -> None:
        if self._sink is not None:
            self._sink(Sample(self.name, self.kind, gaze.t_mono, gaze.t_iso, gaze.to_dict()))

    def stop(self) -> None:
        if self.camera is not None:
            self.camera.stop()
            self.camera.wait(2000)

    def is_active(self) -> bool:
        return self.camera is not None and self.camera.isRunning()
