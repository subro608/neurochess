"""Stockfish via python-chess UCI. Difficulty maps to UCI_Elo / Skill Level / movetime."""
from __future__ import annotations

import time
from typing import Optional

import chess
import chess.engine

from ..config import LevelParams
from ..schema import EngineResult
from .base import ChessEngine

# Stockfish's UCI_Elo accepts only this range; clamp to stay valid.
ELO_MIN, ELO_MAX = 1320, 3190


class StockfishEngine(ChessEngine):
    name = "stockfish"

    def __init__(self, path: str):
        self.path = path
        self._engine = chess.engine.SimpleEngine.popen_uci(path)
        self.available = True
        self._configured_idx: Optional[int] = None

    def _configure(self, level: LevelParams) -> None:
        if self._configured_idx == level.idx:
            return
        opts = {
            "Skill Level": int(level.skill_level),
            "UCI_LimitStrength": bool(level.uci_limit_strength),
        }
        if level.uci_limit_strength:
            opts["UCI_Elo"] = max(ELO_MIN, min(ELO_MAX, int(level.uci_elo)))
        try:
            self._engine.configure(opts)
        except chess.engine.EngineError:
            # some option unsupported -> set what we can, one by one
            for k, v in opts.items():
                try:
                    self._engine.configure({k: v})
                except chess.engine.EngineError:
                    pass
        self._configured_idx = level.idx

    def _limit(self, level: LevelParams) -> chess.engine.Limit:
        return chess.engine.Limit(time=level.movetime_s, depth=level.depth)

    def best_move(self, board: chess.Board, level: LevelParams) -> EngineResult:
        self._configure(level)
        t0 = time.monotonic()
        result = self._engine.play(board, self._limit(level), info=chess.engine.INFO_SCORE)
        dt = time.monotonic() - t0
        score_cp: Optional[int] = None
        is_mate = False
        mate_in = None
        info = result.info or {}
        if "score" in info:
            pov = info["score"].white()
            if pov.is_mate():
                is_mate = True
                mate_in = pov.mate()
            else:
                score_cp = pov.score()
        move = result.move
        return EngineResult(
            uci=move.uci() if move else "0000",
            score_cp=score_cp,
            think_time_s=dt,
            engine=self.name,
            depth=level.depth,
            is_mate=is_mate,
            mate_in=mate_in,
        )

    def analyse_cp(self, board: chess.Board, level: LevelParams) -> Optional[int]:
        try:
            info = self._engine.analyse(board, chess.engine.Limit(time=min(0.15, level.movetime_s)))
            pov = info["score"].white()
            return None if pov.is_mate() else pov.score()
        except Exception:
            return None

    def close(self) -> None:
        try:
            self._engine.quit()
        except Exception:
            pass
