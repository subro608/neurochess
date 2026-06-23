"""GameController — owns the chess.Board, drives human/engine turns, and records
every ply (with its think-window gaze summary) to the SessionRecorder.

Lives on the GUI thread. Talks to the EngineWorker (other thread) purely via signals.
"""
from __future__ import annotations

import random

import chess
import chess.pgn
from PySide6.QtCore import QObject, Signal, Slot

from . import config
from .clock import SessionClock
from .recorder import SessionRecorder
from .schema import EngineResult, MoveRecord
from .vision.gaze import summarize_gaze


class GameController(QObject):
    boardChanged = Signal()
    moveAppended = Signal(object)     # MoveRecord
    statusChanged = Signal(str)
    gameOver = Signal(str)
    inputEnabled = Signal(bool)
    requestEngineMove = Signal(str, int, int)   # fen, level_idx, req_seq -> EngineWorker

    def __init__(self, board: chess.Board, clock: SessionClock, recorder: SessionRecorder):
        super().__init__()
        self.board = board
        self.clock = clock
        self.recorder = recorder
        self.human_color = chess.WHITE
        self.level_idx = config.DEFAULT_LEVEL_IDX
        self.engine_name = "?"
        self._t_last = 0.0
        self._awaiting_engine = False
        self._game_active = False
        self._req_seq = 0          # bumped on new game / each engine ask; drops stale replies
        self._rng = random.Random()

    # -- lifecycle -------------------------------------------------------------
    def start_new_game(self, human_color: bool, level_idx: int) -> None:
        self.board.reset()
        self.recorder.moves.clear()
        self.recorder.clear_signals()   # don't carry a prior game's gaze into this one
        self.human_color = human_color
        self.level_idx = level_idx
        self._t_last = self.clock.mono()
        self._awaiting_engine = False
        self._game_active = True
        self._req_seq += 1         # invalidate any in-flight engine reply from a prior game
        self.boardChanged.emit()
        if self.board.turn != self.human_color:
            self._ask_engine()
        else:
            self.inputEnabled.emit(True)
            self.statusChanged.emit("Your move.")

    def resign(self) -> None:
        if not self._game_active:
            return
        self._game_active = False
        self.inputEnabled.emit(False)
        winner = "Black" if self.human_color == chess.WHITE else "White"
        msg = f"You resigned — {winner} wins."
        self.statusChanged.emit(msg)
        self.gameOver.emit(msg)

    # -- human / engine moves --------------------------------------------------
    @Slot(str)
    def human_move(self, uci: str) -> None:
        if not self._game_active or self._awaiting_engine:
            return
        if self.board.turn != self.human_color:
            return
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return
        if move not in self.board.legal_moves:
            return
        self._commit(move, actor="human", result=None)
        if self._check_over():
            return
        self._ask_engine()

    def _ask_engine(self) -> None:
        self._awaiting_engine = True
        self._req_seq += 1
        self.inputEnabled.emit(False)
        self.statusChanged.emit(f"{config.level_by_idx(self.level_idx).name} bot is thinking…")
        self.requestEngineMove.emit(self.board.fen(), self.level_idx, self._req_seq)

    @Slot(object)
    def on_engine_result(self, res: EngineResult) -> None:
        if not self._game_active:
            return
        if res.req_seq != self._req_seq:
            return  # stale reply from a position we've since abandoned (new game / resign)
        try:
            move = chess.Move.from_uci(res.uci)
        except ValueError:
            move = None
        if move is None or move not in self.board.legal_moves:
            legal = list(self.board.legal_moves)
            if not legal:
                return  # no legal move (shouldn't happen — _check_over() guards this)
            move = self._rng.choice(legal)   # safety net: a random *legal* move
            res = None                        # the engine's eval no longer matches this move
        self._commit(move, actor="engine", result=res)
        self._awaiting_engine = False
        if self._check_over():
            return
        self.inputEnabled.emit(True)
        self.statusChanged.emit("Your move.")

    # -- recording -------------------------------------------------------------
    def _commit(self, move: chess.Move, actor: str, result: EngineResult | None) -> None:
        t_now = self.clock.mono()
        think = t_now - self._t_last
        fen_before = self.board.fen()
        san = self.board.san(move)
        ply = self.board.ply()
        move_number = self.board.fullmove_number
        color = "white" if self.board.turn == chess.WHITE else "black"

        self.board.push(move)
        fen_after = self.board.fen()

        gaze_window = self.recorder.recent_window("gaze", self._t_last, t_now)
        summ = summarize_gaze(gaze_window)

        mr = MoveRecord(
            ply=ply, move_number=move_number, color=color, actor=actor,
            san=san, uci=move.uci(), fen_before=fen_before, fen_after=fen_after,
            t_mono=round(t_now, 4), t_iso=self.clock.iso_at(t_now),
            think_time_s=round(think, 3),
            score_cp=(result.score_cp if result else None),
            is_mate=(result.is_mate if result else False),
            engine=(result.engine if result else None),
            gaze=(summ.to_dict() if summ else None),
        )
        self.recorder.record_move(mr)
        self._t_last = t_now
        self.moveAppended.emit(mr)
        self.boardChanged.emit()

    def _check_over(self) -> bool:
        if self.board.is_game_over(claim_draw=True):
            self._game_active = False
            self.inputEnabled.emit(False)
            msg = self._result_text()
            self.statusChanged.emit(msg)
            self.gameOver.emit(msg)
            return True
        return False

    def _result_text(self) -> str:
        outcome = self.board.outcome(claim_draw=True)
        if outcome is None:
            return "Game over."
        if outcome.winner is None:
            reason = outcome.termination.name.replace("_", " ").title()
            return f"Draw — {reason}."
        winner = "White" if outcome.winner == chess.WHITE else "Black"
        you = (outcome.winner == self.human_color)
        tail = " You win! 🎉" if you else " Bot wins."
        verb = "Checkmate" if outcome.termination == chess.Termination.CHECKMATE else outcome.termination.name.title()
        return f"{verb} — {winner} wins.{tail}"

    # -- export ----------------------------------------------------------------
    def build_pgn(self) -> str:
        level = config.level_by_idx(self.level_idx)
        game = chess.pgn.Game()
        game.headers["Event"] = "NeuroChess session"
        game.headers["Site"] = "local"
        game.headers["Date"] = self.clock.t0_iso[:10].replace("-", ".")
        bot_name = f"{self.engine_name} L{level.idx} {level.name}"
        if self.human_color == chess.WHITE:
            game.headers["White"], game.headers["Black"] = "Human", bot_name
        else:
            game.headers["White"], game.headers["Black"] = bot_name, "Human"

        node = game
        replay = chess.Board()
        for mr in self.recorder.moves:
            mv = chess.Move.from_uci(mr.uci)
            node = node.add_variation(mv)
            parts = []
            if mr.is_mate:
                parts.append("[%eval #]")
            elif mr.score_cp is not None:
                parts.append(f"[%eval {mr.score_cp / 100:.2f}]")
            parts.append(f"{mr.think_time_s:.1f}s")
            if mr.gaze:
                parts.append(f"gaze={mr.gaze.get('dominant_h_dir','?')}/{mr.gaze.get('dominant_v_dir','?')}")
            node.comment = " ".join(parts)
            replay.push(mv)

        game.headers["Result"] = (replay.result(claim_draw=True)
                                  if replay.is_game_over(claim_draw=True) else "*")
        return str(game)

    def export_session(self):
        level = config.level_by_idx(self.level_idx)
        header = {
            "human_color": "white" if self.human_color == chess.WHITE else "black",
            "engine": self.engine_name,
            "level": {"idx": level.idx, "name": level.name, "uci_elo": level.uci_elo},
            "n_moves": len(self.recorder.moves),
            "final_fen": self.board.fen(),
            "result": (self.board.result(claim_draw=True)
                       if self.board.is_game_over(claim_draw=True) else "*"),
        }
        return self.recorder.export(header, self.build_pgn())
