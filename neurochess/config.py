"""Frozen configuration: paths, the difficulty table, and camera/gaze constants.

Everything tunable lives here so the rest of the package never hardcodes a path or
threshold. No GUI or heavy imports — safe to import from tests.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------- paths
PKG_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PKG_DIR.parent
ASSETS_DIR = PROJECT_DIR / "assets"
SESSIONS_DIR = PROJECT_DIR / "sessions"
FACE_MODEL_PATH = ASSETS_DIR / "face_landmarker.task"


def resolve_stockfish() -> str | None:
    """Locate the Stockfish binary, or None -> pure-python fallback engine is used."""
    p = shutil.which("stockfish")
    if p:
        return p
    for cand in ("/opt/homebrew/bin/stockfish", "/usr/local/bin/stockfish", "/usr/bin/stockfish"):
        if Path(cand).exists():
            return cand
    return None


STOCKFISH_PATH = resolve_stockfish()

# ---------------------------------------------------------------- camera / gaze
CAMERA_INDEX = 0
CAM_WIDTH = 640
CAM_HEIGHT = 480
CAM_FPS = 30
MIRROR_PREVIEW = True          # selfie/mirror view; gaze is computed on the mirrored
                               # frame so "left" means the user's own left.
EAR_BLINK_THRESHOLD = 0.18     # eye-aspect-ratio below this == eye closed (blink)

# discrete 3x3 gaze grid thresholds on the [0,1] within-eye ratio
H_LEFT_MAX = 0.43
H_RIGHT_MIN = 0.57
V_UP_MAX = 0.43
V_DOWN_MIN = 0.57

GAZE_HISTORY_SECONDS = 8.0     # recent-gaze ring kept for per-move snapshots


# ---------------------------------------------------------------- difficulty table
@dataclass(frozen=True)
class LevelParams:
    idx: int
    name: str
    description: str
    uci_limit_strength: bool   # if True, Stockfish honours uci_elo and plays weaker
    uci_elo: int               # clamped to Stockfish's [1320, 3190]
    skill_level: int           # 0..20
    movetime_s: float          # per-move think budget
    depth: int                 # Stockfish depth cap
    minimax_depth: int         # search depth for the pure-python fallback


# Stockfish 18 UCI_Elo range is 1320..3190 (validated on this machine).
LEVELS: list[LevelParams] = [
    LevelParams(1, "Beginner",     "Blunders freely (~800-1000)",        True, 1320, 0,  0.05, 4,  1),
    LevelParams(2, "Casual",       "Knows the rules, weak tactics (~1300)", True, 1500, 3,  0.10, 6,  2),
    LevelParams(3, "Intermediate", "Sees simple tactics (~1700)",        True, 1800, 6,  0.20, 8,  3),
    LevelParams(4, "Advanced",     "Solid club player (~2000)",          True, 2100, 10, 0.40, 12, 3),
    LevelParams(5, "Expert",       "Strong, punishes mistakes (~2400)",  True, 2500, 15, 0.80, 16, 4),
    LevelParams(6, "Master",       "Full-strength Stockfish",            False, 3190, 20, 1.50, 20, 4),
]

DEFAULT_LEVEL_IDX = 2  # 1-based -> "Intermediate"


def level_by_idx(idx: int) -> LevelParams:
    for lv in LEVELS:
        if lv.idx == idx:
            return lv
    return LEVELS[DEFAULT_LEVEL_IDX - 1]
