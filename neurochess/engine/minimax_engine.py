"""Pure-python fallback engine: negamax + alpha-beta + piece-square eval.

Only used when the Stockfish binary is missing, so the app ALWAYS runs. Strength is
modest but legal and reasonable; difficulty scales with search depth. A wall-clock
deadline keeps it responsive in the worker thread, and a little root randomness at low
depths keeps games from being identical every time.
"""
from __future__ import annotations

import random
import time
from typing import Optional

import chess

from ..config import LevelParams
from ..schema import EngineResult
from .base import ChessEngine
from .eval_tables import MATERIAL, PST

MATE = 1_000_000


def evaluate_white(board: chess.Board) -> int:
    """Static eval in centipawns, positive = good for White."""
    if board.is_checkmate():
        # side to move is mated
        return -MATE if board.turn == chess.WHITE else MATE
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    score = 0
    for sq, piece in board.piece_map().items():
        val = MATERIAL[piece.piece_type]
        pst = PST[piece.piece_type][sq if piece.color == chess.WHITE else sq ^ 56]
        if piece.color == chess.WHITE:
            score += val + pst
        else:
            score -= val + pst
    return score


def _eval_stm(board: chess.Board) -> int:
    """Eval from the side-to-move's perspective (for negamax)."""
    w = evaluate_white(board)
    return w if board.turn == chess.WHITE else -w


def _ordered_moves(board: chess.Board):
    """Captures first (MVV-LVA-ish) to help alpha-beta pruning."""
    def key(m: chess.Move) -> int:
        if board.is_capture(m):
            victim = board.piece_at(m.to_square)
            attacker = board.piece_at(m.from_square)
            v = MATERIAL[victim.piece_type] if victim else 100  # en passant
            a = MATERIAL[attacker.piece_type] if attacker else 100
            return 10_000 + v - a
        return 0
    return sorted(board.legal_moves, key=key, reverse=True)


class MinimaxEngine(ChessEngine):
    name = "minimax"
    available = True

    def __init__(self, rng_seed: Optional[int] = None):
        self._rng = random.Random(rng_seed)
        self._deadline = 0.0

    def _negamax(self, board: chess.Board, depth: int, alpha: int, beta: int) -> int:
        if board.is_game_over():
            return _eval_stm(board)
        if depth == 0:
            return _eval_stm(board)
        if time.monotonic() > self._deadline:
            return _eval_stm(board)
        best = -MATE - 1
        for move in _ordered_moves(board):
            board.push(move)
            val = -self._negamax(board, depth - 1, -beta, -alpha)
            board.pop()
            if val > best:
                best = val
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break
        return best

    def best_move(self, board: chess.Board, level: LevelParams) -> EngineResult:
        t0 = time.monotonic()
        self._deadline = t0 + max(0.05, level.movetime_s * 4)  # soft cap
        depth = max(1, level.minimax_depth)

        scored: list[tuple[int, chess.Move]] = []
        alpha, beta = -MATE - 1, MATE + 1
        best_val = -MATE - 1
        for move in _ordered_moves(board):
            board.push(move)
            val = -self._negamax(board, depth - 1, -beta, -alpha)
            board.pop()
            scored.append((val, move))
            if val > best_val:
                best_val = val
            if val > alpha:
                alpha = val

        # pick among moves within a small window of the best, for variety at low levels
        window = 0 if depth >= 4 else 25
        top = [m for (v, m) in scored if v >= best_val - window]
        chosen = self._rng.choice(top) if top else scored[0][1]

        # white-relative score
        stm_cp = best_val
        score_cp = stm_cp if board.turn == chess.WHITE else -stm_cp
        is_mate = abs(best_val) > MATE - 10_000
        return EngineResult(
            uci=chosen.uci(),
            score_cp=None if is_mate else int(score_cp),
            think_time_s=time.monotonic() - t0,
            engine=self.name,
            depth=depth,
            is_mate=is_mate,
        )

    def analyse_cp(self, board: chess.Board, level: LevelParams) -> Optional[int]:
        return int(evaluate_white(board))
