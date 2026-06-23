"""NeuroChess — a chess GUI with difficulty-scaled bots, full move tracking, and
webcam eye tracking, built so an Emotiv/EEGPT EEG source can be added later as just
another SignalSource feeding the same time-aligned session log.

Public surface:
    SessionClock      — the one monotonic clock everything timestamps against
    SignalSource      — the extension point for new recording modalities (gaze, EEG, ...)
    SessionRecorder   — collects moves + signal samples, exports PGN + JSON
"""

import os
import sys

# macOS: OpenCV's AVFoundation backend tries to request camera authorization from
# whatever thread first opens the camera. Our capture runs on a worker thread, where
# the auth request cannot spin the main run loop. Skip OpenCV's own request and let
# the OS handle the TCC permission prompt at the process level (we also pre-warm the
# camera on the GUI thread in MainWindow so the dialog appears correctly).
if sys.platform == "darwin":
    os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")

__version__ = "0.1.0"

from .clock import SessionClock, Stamp
from .recorder import SessionRecorder, SignalSource, Sample

__all__ = ["SessionClock", "Stamp", "SessionRecorder", "SignalSource", "Sample", "__version__"]
