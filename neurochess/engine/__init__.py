"""Engine factory: prefer Stockfish, fall back to the pure-python engine."""
from __future__ import annotations

from typing import Optional

from .. import config
from .base import ChessEngine
from .minimax_engine import MinimaxEngine


def make_engine(prefer_stockfish: bool = True, stockfish_path: Optional[str] = None) -> ChessEngine:
    """Return a ready ChessEngine. Never raises for a missing binary — degrades to minimax."""
    path = stockfish_path or config.STOCKFISH_PATH
    if prefer_stockfish and path:
        try:
            from .stockfish_engine import StockfishEngine
            return StockfishEngine(path)
        except Exception as exc:  # binary present but failed to launch / handshake
            print(f"[engine] Stockfish at {path!r} failed to start ({exc}); using minimax fallback.")
    return MinimaxEngine()


__all__ = ["make_engine", "ChessEngine", "MinimaxEngine"]
