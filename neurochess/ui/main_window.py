"""MainWindow — lays out the board, controls, move-history table and webcam preview,
and wires the controller, the engine worker (own thread) and the gaze SignalSource."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, QThread, Slot
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QMessageBox, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from .. import config
from ..clock import SessionClock
from ..engine.worker import EngineWorker
from ..game import GameController
from ..recorder import SessionRecorder
from ..schema import GazeSample
from ..vision.camera_thread import GazeSignalSource
from .board_widget import BoardWidget
from .camera_preview import CameraPreview
from .move_history import MoveHistoryModel


class MainWindow(QMainWindow):
    def __init__(self, prefer_stockfish: bool = True, enable_gaze: bool = True):
        super().__init__()
        self.setWindowTitle("NeuroChess")
        self.enable_gaze = enable_gaze

        # --- core session objects ---
        self.clock = SessionClock()
        self.recorder = SessionRecorder(self.clock, config.SESSIONS_DIR)
        self.board = chess.Board()
        self.controller = GameController(self.board, self.clock, self.recorder)

        # --- widgets ---
        self.board_widget = BoardWidget(self.board)
        self.history_model = MoveHistoryModel()
        self.history_view = QTableView()
        self.history_view.setModel(self.history_model)
        self.history_view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.history_view.verticalHeader().setVisible(False)
        self.history_view.setEditTriggers(QTableView.NoEditTriggers)
        self.history_view.setSelectionMode(QTableView.NoSelection)
        self.preview = CameraPreview()
        self.gaze_label = QLabel("gaze: —")
        self.gaze_label.setStyleSheet("color:#555;")
        self.engine_label = QLabel("engine: starting…")
        self.status = self.statusBar()

        self.color_combo = QComboBox()
        self.color_combo.addItems(["Play White", "Play Black"])
        self.level_combo = QComboBox()
        for lv in config.LEVELS:
            self.level_combo.addItem(f"L{lv.idx} · {lv.name} — {lv.description}", lv.idx)
        self.level_combo.setCurrentIndex(config.DEFAULT_LEVEL_IDX - 1)
        self.new_game_btn = QPushButton("New Game")
        self.resign_btn = QPushButton("Resign")
        self.export_btn = QPushButton("Export PGN + JSON")

        self._build_layout()
        self._wire_engine(prefer_stockfish)
        self._wire_controller()
        self._wire_gaze()

        # start a first game so the board is live immediately
        self.start_new_game()

    # -- layout ---------------------------------------------------------------
    def _build_layout(self) -> None:
        controls = QGroupBox("Game")
        form = QFormLayout(controls)
        form.addRow("Side:", self.color_combo)
        form.addRow("Difficulty:", self.level_combo)
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.new_game_btn)
        btn_row.addWidget(self.resign_btn)
        form.addRow(btn_row)
        form.addRow(self.engine_label)

        cam_box = QGroupBox("Eye tracking")
        cam_layout = QVBoxLayout(cam_box)
        cam_layout.addWidget(self.preview)
        cam_layout.addWidget(self.gaze_label)

        hist_box = QGroupBox("Moves (you + bot)")
        hist_layout = QVBoxLayout(hist_box)
        hist_layout.addWidget(self.history_view)
        hist_layout.addWidget(self.export_btn)

        side = QVBoxLayout()
        side.addWidget(controls)
        side.addWidget(hist_box, stretch=1)
        side.addWidget(cam_box)
        side_widget = QWidget()
        side_widget.setLayout(side)
        side_widget.setFixedWidth(360)

        root = QHBoxLayout()
        root.addWidget(self.board_widget, stretch=1)
        root.addWidget(side_widget)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)
        self.resize(1080, 760)

        self.new_game_btn.clicked.connect(self.start_new_game)
        self.resign_btn.clicked.connect(self.controller.resign)
        self.export_btn.clicked.connect(self._export)

    # -- wiring ---------------------------------------------------------------
    def _wire_engine(self, prefer_stockfish: bool) -> None:
        self.engine_thread = QThread(self)
        self.worker = EngineWorker(prefer_stockfish, config.STOCKFISH_PATH)
        self.worker.moveToThread(self.engine_thread)
        self.controller.requestEngineMove.connect(self.worker.request_move)
        self.worker.moveReady.connect(self.controller.on_engine_result)
        self.worker.engineReady.connect(self._on_engine_ready)
        self.worker.failed.connect(lambda m: self.status.showMessage(f"Engine error: {m}", 8000))
        self.engine_thread.start()

    def _wire_controller(self) -> None:
        self.board_widget.moveRequested.connect(self.controller.human_move)
        self.controller.boardChanged.connect(self.board_widget.refresh)
        self.controller.inputEnabled.connect(self.board_widget.set_input_enabled)
        self.controller.moveAppended.connect(self.history_model.append_move)
        self.controller.moveAppended.connect(lambda _mr: self.history_view.scrollToBottom())
        self.controller.statusChanged.connect(lambda m: self.status.showMessage(m))
        self.controller.gameOver.connect(self._on_game_over)

    def _prewarm_camera(self) -> None:
        """Open the camera once on the GUI/main thread so macOS shows the TCC
        permission dialog with a live run loop, then release it for the worker."""
        try:
            import cv2
            probe = cv2.VideoCapture(config.CAMERA_INDEX)
            if probe.isOpened():
                probe.read()
            probe.release()
        except Exception:
            pass

    def _wire_gaze(self) -> None:
        if not self.enable_gaze:
            self.preview.setText("Eye tracking disabled\n(--no-camera)")
            self.gaze_label.setText("gaze: off")
            return
        if not config.FACE_MODEL_PATH.exists():
            self.preview.setText("Face model missing\nrun ./setup.sh")
            self.gaze_label.setText("gaze: model missing")
            self.status.showMessage(f"Face model not found at {config.FACE_MODEL_PATH}", 8000)
            return
        self._prewarm_camera()
        self.gaze_source = GazeSignalSource(str(config.FACE_MODEL_PATH))
        try:
            self.recorder.register_source(self.gaze_source)  # starts the camera thread
            cam = self.gaze_source.camera
            if cam is not None:
                cam.frameReady.connect(self.preview.set_frame)
                cam.gazeReady.connect(self._on_gaze_hud)
                cam.status.connect(lambda m: self.status.showMessage(m, 6000))
        except Exception as exc:  # noqa: BLE001 — chess must work even if the camera doesn't
            self.preview.setText(f"Eye tracking off\n({exc})")

    # -- slots ----------------------------------------------------------------
    @Slot(str)
    def _on_engine_ready(self, name: str) -> None:
        self.controller.engine_name = name
        label = "Stockfish" if name == "stockfish" else "Built-in (no Stockfish found)"
        self.engine_label.setText(f"engine: {label}")

    @Slot(object)
    def _on_gaze_hud(self, gaze: GazeSample) -> None:
        if not gaze.face_found:
            self.gaze_label.setText("gaze: no face")
        elif gaze.blink:
            self.gaze_label.setText("gaze: blink 👁")
        else:
            self.gaze_label.setText(f"gaze: {gaze.h_dir} / {gaze.v_dir}   (h={gaze.h_ratio:.2f}, v={gaze.v_ratio:.2f})")

    def start_new_game(self) -> None:
        human_color = chess.WHITE if self.color_combo.currentIndex() == 0 else chess.BLACK
        level_idx = self.level_combo.currentData()
        self.history_model.clear()
        self.board_widget.set_orientation(human_color == chess.WHITE)
        self.controller.start_new_game(human_color, level_idx)

    @Slot(str)
    def _on_game_over(self, msg: str) -> None:
        out = None
        try:
            out = self.controller.export_session()
        except Exception as exc:  # noqa: BLE001
            self.status.showMessage(f"Export failed: {exc}", 8000)
        text = msg + (f"\n\nSaved to:\n{out}" if out else "")
        QMessageBox.information(self, "Game over", text)

    def _export(self) -> None:
        try:
            out = self.controller.export_session()
            self.status.showMessage(f"Saved session to {out}", 6000)
        except Exception as exc:  # noqa: BLE001
            self.status.showMessage(f"Export failed: {exc}", 8000)

    # -- shutdown -------------------------------------------------------------
    def closeEvent(self, event) -> None:
        self.recorder.stop_sources()
        # Post shutdown as a NON-blocking queued event: a BlockingQueuedConnection would
        # freeze the GUI thread until the worker drains its queue, which it cannot do while
        # it is mid-search. The worker finishes its current move, runs shutdown(), then quits.
        try:
            from PySide6.QtCore import QMetaObject
            QMetaObject.invokeMethod(self.worker, "shutdown", Qt.QueuedConnection)
        except Exception:
            pass
        self.engine_thread.quit()
        if not self.engine_thread.wait(5000):
            self.engine_thread.terminate()   # last resort if a search is wedged
            self.engine_thread.wait(1000)
        super().closeEvent(event)
