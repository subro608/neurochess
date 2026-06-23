"""The single session clock.

Every timestamp in the app — moves, gaze samples, and (later) EEG samples — comes
from ONE SessionClock instance so events from different modalities can be aligned on
a common monotonic timeline. `t_mono` is seconds since session start (monotonic, immune
to wall-clock adjustments); `t_iso` is the absolute UTC wall time for human reading.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Stamp:
    t_mono: float   # seconds since session start
    t_iso: str      # absolute UTC ISO-8601


class SessionClock:
    def __init__(self) -> None:
        self.session_id = str(uuid.uuid4())
        self._t0_mono = time.monotonic()
        self._t0_wall = time.time()
        self.t0_iso = datetime.now(timezone.utc).isoformat()

    def mono(self) -> float:
        """Seconds since session start."""
        return time.monotonic() - self._t0_mono

    def iso_at(self, t_mono: float) -> str:
        return datetime.fromtimestamp(self._t0_wall + t_mono, tz=timezone.utc).isoformat()

    def iso(self) -> str:
        return self.iso_at(self.mono())

    def stamp(self) -> Stamp:
        m = self.mono()
        return Stamp(m, self.iso_at(m))
