"""Interactive chessboard widget (custom-painted QWidget).

Renders the shared chess.Board with Unicode piece glyphs, supports click-click and
drag moves, highlights the selection, legal targets, last move and a king in check,
and asks for a promotion piece when needed. Emits moveRequested(uci); the controller
validates and applies it, then calls refresh().
"""
from __future__ import annotations

from typing import Optional

import chess
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QInputDialog, QWidget

# solid glyphs (U+265A..F) used for BOTH colors; we paint the fill + an outline so
# white and black pieces are legible on any square.
GLYPH = {
    chess.KING: "♚", chess.QUEEN: "♛", chess.ROOK: "♜",
    chess.BISHOP: "♝", chess.KNIGHT: "♞", chess.PAWN: "♟",
}
LIGHT = QColor(240, 217, 181)
DARK = QColor(181, 136, 99)
SEL = QColor(106, 168, 79, 160)
LASTMOVE = QColor(205, 210, 106, 150)
CHECK = QColor(214, 70, 70, 170)
TARGET = QColor(40, 40, 40, 90)
WHITE_FILL = QColor(250, 250, 250)
WHITE_EDGE = QColor(25, 25, 25)
BLACK_FILL = QColor(30, 30, 30)
BLACK_EDGE = QColor(220, 220, 220)


class BoardWidget(QWidget):
    moveRequested = Signal(str)

    def __init__(self, board: chess.Board):
        super().__init__()
        self.board = board
        self.white_bottom = True
        self.input_enabled = False
        self._selected: Optional[int] = None
        self._targets: set[int] = set()
        self.setMinimumSize(440, 440)

    # -- external API ----------------------------------------------------------
    def set_orientation(self, white_bottom: bool) -> None:
        self.white_bottom = white_bottom
        self.update()

    def set_input_enabled(self, enabled: bool) -> None:
        self.input_enabled = enabled
        if not enabled:
            self._clear_selection()
        self.update()

    def refresh(self) -> None:
        self._clear_selection()
        self.update()

    # -- geometry --------------------------------------------------------------
    def _square_px(self) -> int:
        return min(self.width(), self.height()) // 8

    def _origin(self) -> tuple[int, int]:
        s = self._square_px() * 8
        return (self.width() - s) // 2, (self.height() - s) // 2

    def _square_to_colrow(self, square: int) -> tuple[int, int]:
        file = chess.square_file(square)
        rank = chess.square_rank(square)
        if self.white_bottom:
            return file, 7 - rank
        return 7 - file, rank

    def _pixel_to_square(self, x: int, y: int) -> Optional[int]:
        s = self._square_px()
        ox, oy = self._origin()
        col = (x - ox) // s
        row = (y - oy) // s
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        if self.white_bottom:
            file, rank = col, 7 - row
        else:
            file, rank = 7 - col, row
        return chess.square(int(file), int(rank))

    # -- painting --------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self._square_px()
        ox, oy = self._origin()

        last = self.board.move_stack[-1] if self.board.move_stack else None
        king_sq = None
        if self.board.is_check():
            king_sq = self.board.king(self.board.turn)

        glyph_font = QFont()
        glyph_font.setPixelSize(int(s * 0.74))
        coord_font = QFont()
        coord_font.setPixelSize(max(9, int(s * 0.16)))

        for square in chess.SQUARES:
            col, row = self._square_to_colrow(square)
            x, y = ox + col * s, oy + row * s
            base = LIGHT if (chess.square_file(square) + chess.square_rank(square)) % 2 else DARK
            p.fillRect(x, y, s, s, base)

            if last is not None and square in (last.from_square, last.to_square):
                p.fillRect(x, y, s, s, LASTMOVE)
            if square == self._selected:
                p.fillRect(x, y, s, s, SEL)
            if square == king_sq:
                p.fillRect(x, y, s, s, CHECK)

            piece = self.board.piece_at(square)
            if piece is not None:
                self._draw_piece(p, glyph_font, x, y, s, piece)

            if square in self._targets:
                p.setBrush(TARGET)
                p.setPen(Qt.NoPen)
                if self.board.piece_at(square) is None:
                    r = s * 0.16
                    p.drawEllipse(QRectF(x + s / 2 - r, y + s / 2 - r, 2 * r, 2 * r))
                else:
                    pen = QPen(TARGET, max(3, int(s * 0.07)))
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    m = s * 0.08
                    p.drawEllipse(QRectF(x + m, y + m, s - 2 * m, s - 2 * m))

        # rank/file coordinates along edges
        p.setFont(coord_font)
        p.setPen(QColor(90, 70, 50))
        files = "abcdefgh" if self.white_bottom else "hgfedcba"
        ranks = "12345678" if self.white_bottom else "87654321"
        for c in range(8):
            p.drawText(ox + c * s + 3, oy + 8 * s - 3, files[c])
        for r in range(8):
            p.drawText(ox + 2, oy + r * s + coord_font.pixelSize(), ranks[7 - r])
        p.end()

    def _draw_piece(self, p: QPainter, font: QFont, x: int, y: int, s: int, piece: chess.Piece) -> None:
        p.setFont(font)
        rect = QRectF(x, y, s, s)
        glyph = GLYPH[piece.piece_type]
        fill = WHITE_FILL if piece.color == chess.WHITE else BLACK_FILL
        edge = WHITE_EDGE if piece.color == chess.WHITE else BLACK_EDGE
        off = max(1, int(s * 0.02))
        p.setPen(edge)
        for dx, dy in ((-off, 0), (off, 0), (0, -off), (0, off), (-off, -off), (off, off), (-off, off), (off, -off)):
            p.drawText(rect.translated(dx, dy), Qt.AlignCenter, glyph)
        p.setPen(fill)
        p.drawText(rect, Qt.AlignCenter, glyph)

    # -- interaction -----------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if not self.input_enabled:
            return
        sq = self._pixel_to_square(int(event.position().x()), int(event.position().y()))
        if sq is None:
            return
        piece = self.board.piece_at(sq)
        if piece is not None and piece.color == self.board.turn:
            self._select(sq)
        elif self._selected is not None and sq in self._targets:
            self._try_move(self._selected, sq)
        else:
            self._clear_selection()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if not self.input_enabled or self._selected is None:
            return
        sq = self._pixel_to_square(int(event.position().x()), int(event.position().y()))
        if sq is None or sq == self._selected:
            return  # click-click: keep selection for the next click
        if sq in self._targets:
            self._try_move(self._selected, sq)
            self.update()

    def _select(self, sq: int) -> None:
        self._selected = sq
        self._targets = {m.to_square for m in self.board.legal_moves if m.from_square == sq}

    def _clear_selection(self) -> None:
        self._selected = None
        self._targets = set()

    def _try_move(self, frm: int, to: int) -> None:
        promo = ""
        piece = self.board.piece_at(frm)
        if piece is not None and piece.piece_type == chess.PAWN and chess.square_rank(to) in (0, 7):
            promo = self._ask_promotion()
            if promo is None:
                self._clear_selection()
                return
        uci = chess.square_name(frm) + chess.square_name(to) + promo
        self._clear_selection()
        self.moveRequested.emit(uci)

    def _ask_promotion(self) -> Optional[str]:
        items = ["Queen", "Rook", "Bishop", "Knight"]
        code = {"Queen": "q", "Rook": "r", "Bishop": "b", "Knight": "n"}
        choice, ok = QInputDialog.getItem(self, "Promotion", "Promote pawn to:", items, 0, False)
        return code[choice] if ok else None
