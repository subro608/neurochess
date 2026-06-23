"""Engine abstraction. Both StockfishEngine and MinimaxEngine satisfy this, so the
rest of the app never cares which one is running."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import chess

from ..config import LevelParams
from ..schema import EngineResult


class ChessEngine(ABC):
    name: str = "engine"
    available: bool = True

    @abstractmethod
    def best_move(self, board: chess.Board, level: LevelParams) -> EngineResult:
        """Choose a move for the side to move under the given difficulty level."""

    @abstractmethod
    def analyse_cp(self, board: chess.Board, level: LevelParams) -> Optional[int]:
        """White-relative centipawn eval of the position (None if unavailable)."""

    def close(self) -> None:
        pass
