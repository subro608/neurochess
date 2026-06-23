"""Application entry point."""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="NeuroChess — chess + eye tracking")
    parser.add_argument("--no-stockfish", action="store_true",
                        help="force the built-in pure-python engine even if Stockfish is installed")
    parser.add_argument("--no-camera", action="store_true",
                        help="disable webcam eye tracking (chess only)")
    args = parser.parse_args()

    from PySide6.QtWidgets import QApplication
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    win = MainWindow(prefer_stockfish=not args.no_stockfish, enable_gaze=not args.no_camera)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
