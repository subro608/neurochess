"""Canonical data records — the on-disk schema.

These dataclasses are the contract between gameplay, recording, and export. Keep them
plain (no Qt, no heavy deps) so they serialize cleanly to JSON and are easy to test.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class EngineResult:
    """What an engine returns for one move."""
    uci: str
    score_cp: Optional[int]      # white-relative centipawns (None if unknown)
    think_time_s: float
    engine: str                  # "stockfish" | "minimax"
    depth: Optional[int] = None
    is_mate: bool = False
    mate_in: Optional[int] = None
    req_seq: int = 0             # echoes the request token, so stale replies are dropped


@dataclass
class GazeSample:
    """One webcam frame's worth of gaze estimate, stamped on the session clock."""
    t_mono: float
    t_iso: str
    face_found: bool
    h_ratio: Optional[float] = None   # 0=user-left .. 1=user-right (mirrored frame)
    v_ratio: Optional[float] = None   # 0=up .. 1=down
    h_dir: str = "none"               # left | center | right | none
    v_dir: str = "none"               # up | center | down | none
    ear: Optional[float] = None       # mean eye-aspect-ratio
    blink: bool = False
    left_iris: Optional[list] = None  # [x, y] pixel center in the (mirrored) frame
    right_iris: Optional[list] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GazeSummary:
    """Aggregate of the gaze samples that fell inside one move's think window."""
    n_samples: int
    face_fraction: float              # fraction of samples with a face detected
    blink_count: int
    mean_h: Optional[float]
    mean_v: Optional[float]
    dominant_h_dir: str
    dominant_v_dir: str
    dwell: dict = field(default_factory=dict)   # "left"/"center"/... -> fraction

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MoveRecord:
    """One half-move (ply) by either the human or the engine."""
    ply: int                 # 0-based
    move_number: int         # 1-based full-move number
    color: str               # white | black
    actor: str               # human | engine
    san: str
    uci: str
    fen_before: str
    fen_after: str
    t_mono: float            # when the move was committed
    t_iso: str
    think_time_s: float
    score_cp: Optional[int] = None
    is_mate: bool = False
    engine: Optional[str] = None       # engine name if actor == engine
    gaze: Optional[dict] = None        # GazeSummary.to_dict() during the think window

    def to_dict(self) -> dict:
        return asdict(self)
