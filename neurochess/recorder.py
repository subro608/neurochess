"""SessionRecorder + the SignalSource extension point.

`SignalSource` is THE seam for adding recording modalities. Gaze (the webcam) is the
first implementation; the future Emotiv/EEGPT EEG stream becomes a second one with
ZERO changes to the chess or GUI code — it just `register_source()`s another
SignalSource that pushes Samples onto the same clock. This deliberately mirrors the
epocx_eegpt ring-buffer/hop/off-thread design.

The recorder is thread-safe: signal sources call `ingest()` from their own threads;
the GUI thread calls `record_move()` and `export()`.
"""
from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .clock import SessionClock
from .schema import MoveRecord


@dataclass
class Sample:
    source: str
    kind: str          # "gaze" | "eeg" | ...
    t_mono: float
    t_iso: str
    payload: dict


class SignalSource(ABC):
    """A time-stamped recording modality.

    Implementations own their own capture thread/process and push Samples to the
    `sink` they are handed in `start()`. Contract intentionally small so an EEG
    source (Emotiv Cortex -> EEGPT) can implement it without touching anything else.
    """
    name: str = "source"
    kind: str = "generic"

    @abstractmethod
    def start(self, clock: SessionClock, sink: Callable[[Sample], None]) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def is_active(self) -> bool: ...


class SessionRecorder:
    def __init__(self, clock: SessionClock, sessions_dir: Path):
        self.clock = clock
        self.sessions_dir = Path(sessions_dir)
        self.moves: list[MoveRecord] = []
        self.sources: list[SignalSource] = []
        self.meta: dict = {}
        self._lock = threading.Lock()
        self._samples: dict[str, list] = {}            # kind -> full log of payloads (with t_mono)
        self._recent: dict[str, deque] = {}            # kind -> recent (t_mono, payload) ring
        self._maxlen: dict[str, int] = {}              # kind -> ring size

    # -- sources ---------------------------------------------------------------
    def register_source(self, source: SignalSource, recent_maxlen: int = 8192) -> None:
        self.sources.append(source)
        self._maxlen[source.kind] = recent_maxlen
        self._samples.setdefault(source.kind, [])
        self._recent.setdefault(source.kind, deque(maxlen=recent_maxlen))
        source.start(self.clock, self.ingest)

    def ingest(self, s: Sample) -> None:
        """Called from a signal source's own thread."""
        with self._lock:
            self._samples.setdefault(s.kind, []).append(s.payload)
            dq = self._recent.get(s.kind)
            if dq is None:
                dq = deque(maxlen=self._maxlen.get(s.kind, 8192))
                self._recent[s.kind] = dq
            dq.append((s.t_mono, s.payload))

    def clear_signals(self) -> None:
        """Drop accumulated signal samples (e.g. when a new game starts within a session)."""
        with self._lock:
            for k in self._samples:
                self._samples[k] = []
            for dq in self._recent.values():
                dq.clear()

    def recent_window(self, kind: str, t_from: float, t_to: float) -> list[dict]:
        with self._lock:
            return [p for (t, p) in list(self._recent.get(kind, ())) if t_from <= t <= t_to]

    def stop_sources(self) -> None:
        for s in self.sources:
            try:
                s.stop()
            except Exception:
                pass

    # -- moves -----------------------------------------------------------------
    def record_move(self, mr: MoveRecord) -> None:
        with self._lock:
            self.moves.append(mr)

    # -- export ----------------------------------------------------------------
    def export(self, header: dict, pgn_text: str) -> Path:
        """Write sessions/<t0>_<id8>/ with game.pgn + session.json. Returns the dir."""
        stamp = self.clock.t0_iso.replace(":", "").replace("-", "")[:15]
        out = self.sessions_dir / f"{stamp}_{self.clock.session_id[:8]}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "game.pgn").write_text(pgn_text, encoding="utf-8")
        with self._lock:
            doc = {
                "schema_version": 1,
                "session_id": self.clock.session_id,
                "t0_iso": self.clock.t0_iso,
                "header": header,
                "meta": self.meta,
                "moves": [m.to_dict() for m in self.moves],
                "signals": {kind: list(payloads) for kind, payloads in self._samples.items()},
                "signal_counts": {kind: len(p) for kind, p in self._samples.items()},
            }
        (out / "session.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
        return out
