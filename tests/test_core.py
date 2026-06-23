"""Camera-free unit tests: clock, engine, gaze math, recorder, and a full simulated
game through the controller (no Stockfish, no webcam needed).

Run with:  .venv/bin/python -m pytest tests/ -q
       or:  .venv/bin/python tests/test_core.py
"""
from __future__ import annotations

import json
import os
import tempfile
import time

import numpy as np

# headless Qt — no display/camera required
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess

from neurochess.clock import SessionClock
from neurochess.config import LEVELS
from neurochess.engine import make_engine
from neurochess.engine.minimax_engine import MinimaxEngine, evaluate_white
from neurochess.recorder import Sample, SessionRecorder
from neurochess.schema import EngineResult, MoveRecord
from neurochess.vision.landmarks import EYES, NUM_LANDMARKS
from neurochess.vision.gaze import estimate_gaze, summarize_gaze


def test_clock_monotonic():
    c = SessionClock()
    a = c.mono()
    time.sleep(0.005)
    b = c.mono()
    assert b > a >= 0
    assert c.iso_at(0).endswith("+00:00")
    assert len(c.session_id) == 36


def test_minimax_legal_and_eval_symmetric():
    assert evaluate_white(chess.Board()) == 0  # symmetric start
    eng = MinimaxEngine(rng_seed=0)
    board = chess.Board()
    res = eng.best_move(board, LEVELS[2])
    assert chess.Move.from_uci(res.uci) in board.legal_moves
    assert res.engine == "minimax"


def test_factory_fallback_without_stockfish():
    eng = make_engine(prefer_stockfish=False)
    assert isinstance(eng, MinimaxEngine)


def _synthetic_face(h_off_a=0.0, h_off_b=0.0, v_off=0.0, closed=False) -> np.ndarray:
    """Build a 478x2 landmark array for a face. iris offset moves gaze; closed=blink."""
    pts = np.zeros((NUM_LANDMARKS, 2))

    def set_eye(eye, ox, ix, top_y, bot_y, cx, cy):
        cy_top, cy_bot = (cy - 1, cy + 1) if closed else (top_y, bot_y)
        pts[eye["outer"]] = (ox, cy)
        pts[eye["inner"]] = (ix, cy)
        pts[eye["top"]] = ((ox + ix) / 2, cy_top)
        pts[eye["bottom"]] = ((ox + ix) / 2, cy_bot)
        for k in eye["iris"]:
            pts[k] = (cx, cy + v_off)

    # eye A around x∈[100,160], eye B around x∈[200,260], centerline y=100
    set_eye(EYES[0], 100, 160, 85, 115, 130 + h_off_a, 100)
    set_eye(EYES[1], 200, 260, 85, 115, 230 + h_off_b, 100)
    return pts


def test_gaze_center_left_right_up_down_blink():
    g = estimate_gaze(_synthetic_face(), 640, 480)
    assert g.face_found and not g.blink and g.h_dir == "center" and g.v_dir == "center"

    # iris toward larger x (inner corners at x=160/260) => "right"
    gr = estimate_gaze(_synthetic_face(h_off_a=25, h_off_b=25), 640, 480)
    assert gr.h_dir == "right"
    gl = estimate_gaze(_synthetic_face(h_off_a=-25, h_off_b=-25), 640, 480)
    assert gl.h_dir == "left"

    gu = estimate_gaze(_synthetic_face(v_off=-12), 640, 480)
    assert gu.v_dir == "up"
    gd = estimate_gaze(_synthetic_face(v_off=12), 640, 480)
    assert gd.v_dir == "down"

    gb = estimate_gaze(_synthetic_face(closed=True), 640, 480)
    assert gb.face_found and gb.blink

    # too-few landmarks => no face
    assert not estimate_gaze(np.zeros((10, 2)), 640, 480).face_found


def test_iris_eye_pairing():
    """left_iris/right_iris must come from their own eye regions (eye A ~x130, eye B ~x230),
    so a swap of IRIS_A/IRIS_B vs EYE_A/EYE_B would be caught."""
    g = estimate_gaze(_synthetic_face(), 640, 480)
    assert g.left_iris is not None and g.right_iris is not None
    assert 100 <= g.left_iris[0] <= 160, g.left_iris
    assert 200 <= g.right_iris[0] <= 260, g.right_iris


def test_summarize_gaze():
    samples = [
        estimate_gaze(_synthetic_face(), 640, 480).to_dict(),
        estimate_gaze(_synthetic_face(h_off_a=25, h_off_b=25), 640, 480).to_dict(),
        estimate_gaze(_synthetic_face(closed=True), 640, 480).to_dict(),
    ]
    s = summarize_gaze(samples)
    assert s.n_samples == 3
    assert s.blink_count == 1
    assert 0.0 <= s.face_fraction <= 1.0
    assert summarize_gaze([]) is None


def test_move_record_json_roundtrip():
    mr = MoveRecord(ply=0, move_number=1, color="white", actor="human",
                    san="e4", uci="e2e4", fen_before="x", fen_after="y",
                    t_mono=1.0, t_iso="t", think_time_s=0.5, score_cp=20)
    d = mr.to_dict()
    assert json.loads(json.dumps(d))["uci"] == "e2e4"


def test_recorder_ingest_and_window():
    c = SessionClock()
    with tempfile.TemporaryDirectory() as tmp:
        rec = SessionRecorder(c, tmp)
        for t in (0.1, 0.2, 0.9):
            rec.ingest(Sample("gaze", "gaze", t, c.iso_at(t), {"face_found": True, "h_ratio": 0.5}))
        assert len(rec.recent_window("gaze", 0.0, 0.5)) == 2
        assert len(rec.recent_window("gaze", 0.0, 1.0)) == 3


def test_full_simulated_game_and_export():
    """Fool's mate driven through the controller; engine moves injected manually."""
    from PySide6.QtWidgets import QApplication
    _ = QApplication.instance() or QApplication([])

    from neurochess.game import GameController

    c = SessionClock()
    with tempfile.TemporaryDirectory() as tmp:
        rec = SessionRecorder(c, tmp)
        board = chess.Board()
        ctrl = GameController(board, c, rec)
        ctrl.engine_name = "test"

        over = []
        ctrl.gameOver.connect(lambda m: over.append(m))
        ctrl.start_new_game(chess.WHITE, 1)

        ctrl.human_move("f2f3")
        ctrl.on_engine_result(EngineResult(uci="e7e5", score_cp=10, think_time_s=0.1,
                                           engine="test", req_seq=ctrl._req_seq))
        ctrl.human_move("g2g4")
        ctrl.on_engine_result(EngineResult(uci="d8h4", score_cp=-9000, think_time_s=0.1,
                                           engine="test", req_seq=ctrl._req_seq))

        assert board.is_checkmate()
        assert len(rec.moves) == 4
        assert over and "Checkmate" in over[0]

        pgn = ctrl.build_pgn()
        # comments are interleaved, so check the SANs + result are present in order
        for tok in ("f3", "e5", "g4", "Qh4#", "0-1"):
            assert tok in pgn, f"missing {tok!r} in PGN"
        out = ctrl.export_session()
        doc = json.loads((out / "session.json").read_text())
        assert doc["header"]["result"] == "0-1"
        assert len(doc["moves"]) == 4
        assert (out / "game.pgn").exists()


def test_stale_engine_reply_is_dropped():
    """A reply whose req_seq no longer matches (new game / resign mid-think) is ignored."""
    from PySide6.QtWidgets import QApplication
    _ = QApplication.instance() or QApplication([])
    from neurochess.game import GameController

    c = SessionClock()
    with tempfile.TemporaryDirectory() as tmp:
        rec = SessionRecorder(c, tmp)
        board = chess.Board()
        ctrl = GameController(board, c, rec)
        ctrl.start_new_game(chess.WHITE, 1)
        ctrl.human_move("e2e4")               # -> engine asked, _req_seq advanced
        plies = len(board.move_stack)
        # stale reply (old token) must be ignored
        ctrl.on_engine_result(EngineResult(uci="e7e5", score_cp=0, think_time_s=0.1,
                                           engine="test", req_seq=ctrl._req_seq - 1))
        assert len(board.move_stack) == plies, "stale reply was wrongly applied"
        # correct reply applies
        ctrl.on_engine_result(EngineResult(uci="e7e5", score_cp=0, think_time_s=0.1,
                                           engine="test", req_seq=ctrl._req_seq))
        assert len(board.move_stack) == plies + 1


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\nAll {len(fns)} tests passed.")
