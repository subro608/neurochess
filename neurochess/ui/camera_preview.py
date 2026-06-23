"""Webcam preview pane — shows the latest (already overlaid) frame from the camera
thread, keeping aspect ratio."""
from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel


class CameraPreview(QLabel):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 240)
        self.setAlignment(Qt.AlignCenter)
        self.setText("Webcam starting…")
        self.setStyleSheet("background:#111; color:#888; border-radius:6px;")
        self._last: QImage | None = None

    @Slot(QImage)
    def set_frame(self, img: QImage) -> None:
        self._last = img
        self._render()

    def _render(self) -> None:
        if self._last is None:
            return
        pm = QPixmap.fromImage(self._last).scaled(
            self.width(), self.height(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.setPixmap(pm)

    def resizeEvent(self, event) -> None:
        self._render()
        super().resizeEvent(event)
