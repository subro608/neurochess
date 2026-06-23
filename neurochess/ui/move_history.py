"""Live move-history table model — one row per ply, tracking BOTH players' moves
with eval, think-time, and the dominant gaze direction during the think window."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from ..schema import MoveRecord

HEADERS = ["#", "By", "Move", "Eval", "Time", "Gaze"]


class MoveHistoryModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._rows: list[list[str]] = []

    def append_move(self, mr: MoveRecord) -> None:
        self.beginInsertRows(QModelIndex(), len(self._rows), len(self._rows))
        self._rows.append(self._format(mr))
        self.endInsertRows()

    def clear(self) -> None:
        self.beginResetModel()
        self._rows = []
        self.endResetModel()

    @staticmethod
    def _format(mr: MoveRecord) -> list[str]:
        num = f"{mr.move_number}." if mr.color == "white" else f"{mr.move_number}…"
        by = "You" if mr.actor == "human" else "Bot"
        if mr.is_mate:
            ev = "#"
        elif mr.score_cp is None:
            ev = "–"
        else:
            ev = f"{mr.score_cp / 100:+.2f}"
        tm = f"{mr.think_time_s:.1f}s"
        gz = "–"
        if mr.gaze:
            h = (mr.gaze.get("dominant_h_dir") or "–")[:1].upper()
            v = (mr.gaze.get("dominant_v_dir") or "–")[:1].upper()
            gz = f"{h}/{v}"
        return [num, by, mr.san, ev, tm, gz]

    # Qt model API
    def rowCount(self, parent=QModelIndex()) -> int:
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.DisplayRole:
            return self._rows[index.row()][index.column()]
        if role == Qt.TextAlignmentRole and index.column() in (0, 3, 4, 5):
            return int(Qt.AlignCenter)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return HEADERS[section]
        return None
