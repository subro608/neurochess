#!/usr/bin/env bash
# NeuroChess one-shot setup for macOS (Apple Silicon) / Python 3.12.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
echo "==> Using $($PY --version) at $(command -v $PY)"

if [ ! -d .venv ]; then
  echo "==> Creating .venv"
  "$PY" -m venv .venv
fi
echo "==> Installing dependencies"
.venv/bin/python -m pip install --upgrade pip wheel >/dev/null
.venv/bin/python -m pip install -r requirements.txt

MODEL="assets/face_landmarker.task"
if [ ! -f "$MODEL" ]; then
  echo "==> Downloading MediaPipe face_landmarker model (one-time, ~3.6 MB)"
  mkdir -p assets
  curl -sSL -o "$MODEL" \
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
fi
echo "==> Face model present: $MODEL"

if command -v stockfish >/dev/null 2>&1; then
  echo "==> Stockfish found: $(command -v stockfish)"
else
  echo "!!  Stockfish NOT found. Install for strong bots:  brew install stockfish"
  echo "    (the app still runs with a built-in pure-python engine.)"
fi

cat <<'EOF'

==> Done. Run it with:
      .venv/bin/python -m neurochess

    Options:
      --no-camera      chess only, skip webcam eye tracking
      --no-stockfish   force the built-in engine

    macOS will ask for Camera permission on first run. If you denied it:
      System Settings > Privacy & Security > Camera > enable your terminal/IDE.
EOF
