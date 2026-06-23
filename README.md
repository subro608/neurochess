# NeuroChess

A desktop chess GUI where you play difficulty-scaled bots while your **moves** and your
**eyes** are recorded on one synchronized timeline. Built as the front end for a
neuroscience setup: it is designed so an **EMOTIV EPOC X → EEGPT** EEG stream can be
added later as just another recording source — no rewrite of the chess or GUI code.

> Status: phases 1 & 2 (chess + bots + move tracking, and webcam eye tracking) are
> implemented and tested. The Emotiv/EEG phase is stubbed via a clean extension point
> (see *Adding EEG* below) and intentionally deferred until the device is on hand.

## Features

- **Play vs bots, 6 difficulty levels** — Stockfish (UCI_Elo / Skill Level / think-time),
  with a graceful **pure-python fallback** engine if Stockfish isn't installed, so it
  always runs. Pick your color; legal-move highlights, check/checkmate/draw detection,
  last-move and check highlighting, pawn-promotion picker.
- **Full move tracking** — every ply by you *and* the bot is logged with SAN, UCI, FEN
  before/after, monotonic + wall-clock timestamps, think-time, engine eval (centipawns),
  and the dominant gaze direction during that move's think window. Live move table +
  one-click **PGN + JSON export**.
- **Webcam eye tracking** — MediaPipe **FaceLandmarker** (iris-refined, 478 landmarks)
  estimates per-eye gaze ratio, a discrete 3×3 direction (left/center/right × up/center/down),
  and blink (EAR), at camera rate, on a background thread. Live preview with iris overlay.
  Gaze samples are logged on the **same session clock** as the moves.

## Setup

macOS (Apple Silicon), Python 3.12:

```bash
./setup.sh                 # venv + deps + model download + stockfish check
.venv/bin/python -m neurochess
```

Optional flags: `--no-camera` (chess only), `--no-stockfish` (force built-in engine).

For strong bots: `brew install stockfish`. macOS will prompt for **Camera** permission
on first run (System Settings → Privacy & Security → Camera).

## Difficulty levels

| Level | Name | Stockfish | feel |
|------:|------|-----------|------|
| 1 | Beginner | UCI_Elo 1320, Skill 0, 0.05 s | blunders freely |
| 2 | Casual | UCI_Elo 1500, Skill 3, 0.10 s | ~1300 |
| 3 | Intermediate | UCI_Elo 1800, Skill 6, 0.20 s | ~1700 |
| 4 | Advanced | UCI_Elo 2100, Skill 10, 0.40 s | ~2000 |
| 5 | Expert | UCI_Elo 2500, Skill 15, 0.80 s | ~2400 |
| 6 | Master | full strength, Skill 20, 1.5 s | strongest |

The fallback engine scales by search depth (negamax + alpha-beta + piece-square eval).

## Data outputs

Each finished game (or the Export button) writes `sessions/<timestamp>_<id>/`:

- **`game.pgn`** — standard PGN with `{[%eval ..] <think>s gaze=h/v}` comments per move.
- **`session.json`** — `header` (color, level, engine, result, final FEN), `moves[]`
  (the full per-ply records above), and `signals.gaze[]` (every raw gaze sample).
  Everything is timestamped on one monotonic clock, so gaze (and later EEG) align to moves.

## Architecture

```
neurochess/
  clock.py        SessionClock — the one monotonic clock everything stamps against
  recorder.py     SessionRecorder + SignalSource ABC  ← the extension point
  schema.py       MoveRecord / GazeSample / GazeSummary dataclasses (the on-disk schema)
  config.py       paths, the difficulty table, camera/gaze thresholds
  game.py         GameController — drives turns, records every ply + its gaze window
  engine/         ChessEngine ABC, StockfishEngine, MinimaxEngine, factory, QThread worker
  vision/         FaceLandmarker gaze math, CameraThread, GazeSignalSource, overlay
  ui/             BoardWidget, MoveHistory table, CameraPreview, MainWindow
```

Threads: the GUI thread owns all widgets; the **engine** runs on its own QThread; the
**camera + gaze** run on another. Cross-thread results arrive via Qt signals.

### Adding EEG later (the Emotiv seam)

`SignalSource` (in `recorder.py`) is the single extension point. Gaze is one
implementation (`GazeSignalSource`). To add EEG, write an `EmotivSource(SignalSource)`
that pulls from the existing `epocx_eegpt` Cortex→EEGPT pipeline and pushes `Sample`s,
then `recorder.register_source(EmotivSource(...))`. It lands in the same time-aligned
`session.json` under `signals.eeg[]` — **no changes** to the chess or GUI code. This
mirrors the epocx_eegpt ring-buffer / hop / off-thread design.

## Caveats

- Gaze here is **direction + blink**, not calibrated screen coordinates. A 9-point
  calibration to map gaze → board squares is a planned add-on (the math hooks are in
  `vision/gaze.py`).
- Webcam gaze is frontally-lit and head-pose sensitive; treat it as coarse attention,
  not precise fixation, until calibrated.

## Tests

```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=. .venv/bin/python tests/test_core.py
```

Camera-free: clock, engine fallback, gaze math, recorder, and a full simulated game
through the controller with PGN/JSON export.
