"""EngineWorker — runs on its own QThread so engine search never blocks the GUI.

The engine instance is created lazily inside the worker thread (on the first
request_move), so the Stockfish subprocess pipes are owned by that thread.
"""
from __future__ import annotations

import chess
from PySide6.QtCore import QObject, Signal, Slot

from .. import config
from . import make_engine


class EngineWorker(QObject):
    moveReady = Signal(object)    # EngineResult
    engineReady = Signal(str)     # engine name, once known
    failed = Signal(str)

    def __init__(self, prefer_stockfish: bool = True, stockfish_path: str | None = None):
        super().__init__()
        self._prefer = prefer_stockfish
        self._path = stockfish_path
        self._engine = None

    def _ensure(self):
        if self._engine is None:
            self._engine = make_engine(self._prefer, self._path)
            self.engineReady.emit(self._engine.name)
        return self._engine

    @Slot(str, int, int)
    def request_move(self, fen: str, level_idx: int, req_seq: int = 0) -> None:
        try:
            engine = self._ensure()
            board = chess.Board(fen)
            level = config.level_by_idx(level_idx)
            result = engine.best_move(board, level)
            result.req_seq = req_seq
            self.moveReady.emit(result)
        except Exception as exc:  # noqa: BLE001 - surface to GUI, never crash the thread
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    @Slot()
    def shutdown(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None
