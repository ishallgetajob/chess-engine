"""
Board representation, move generation and game state.

The board is an 8x8 list of lists. board[0] is rank 8 (black's back rank) and
board[7] is rank 1 (white's back rank); column 0 is the a-file.

Pieces are 2-character strings: colour ('w' or 'b') followed by the piece type
('P', 'N', 'B', 'R', 'Q', 'K'), e.g. 'wP' or 'bK'. Empty squares are '--'.
"""
import random

FILES = "abcdefgh"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

KNIGHT_DIRS = ((-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1))
KING_DIRS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
ROOK_DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))
BISHOP_DIRS = ((-1, -1), (-1, 1), (1, -1), (1, 1))

# Castling rights are stored as a 4-bit mask.
WK, WQ, BK, BQ = 1, 2, 4, 8

# Moving a piece from/to one of these squares removes the matching castling rights
# (king or rook moved, or rook captured). AND the current rights with both masks.
CASTLE_MASK = [[15] * 8 for _ in range(8)]
CASTLE_MASK[7][4] = 15 & ~(WK | WQ)
CASTLE_MASK[7][7] = 15 & ~WK
CASTLE_MASK[7][0] = 15 & ~WQ
CASTLE_MASK[0][4] = 15 & ~(BK | BQ)
CASTLE_MASK[0][7] = 15 & ~BK
CASTLE_MASK[0][0] = 15 & ~BQ

# Zobrist hashing: one random 64-bit number per (piece, square), plus side to move,
# castling rights and en passant file. XOR-ing them gives a near-unique position key,
# used for the transposition table and repetition detection.
_rng = random.Random(2026)
ZOBRIST_PIECE = {
    c + p: [[_rng.getrandbits(64) for _ in range(8)] for _ in range(8)]
    for c in "wb" for p in "PNBRQK"
}
ZOBRIST_SIDE = _rng.getrandbits(64)
ZOBRIST_CASTLE = [_rng.getrandbits(64) for _ in range(16)]
ZOBRIST_EP = [_rng.getrandbits(64) for _ in range(8)]


def square_name(r, c):
    return FILES[c] + str(8 - r)


def parse_square(name):
    return 8 - int(name[1]), FILES.index(name[0])


class Move:
    __slots__ = ("sr", "sc", "er", "ec", "piece_moved", "piece_captured",
                 "promotion", "en_passant", "castle")

    def __init__(self, sr, sc, er, ec, board, promotion=None, en_passant=False, castle=False):
        self.sr, self.sc, self.er, self.ec = sr, sc, er, ec
        self.piece_moved = board[sr][sc]
        if en_passant:
            self.piece_captured = "bP" if self.piece_moved[0] == "w" else "wP"
        else:
            self.piece_captured = board[er][ec]
        self.promotion = promotion  # 'Q', 'R', 'B', 'N' or None
        self.en_passant = en_passant
        self.castle = castle

    def is_capture(self):
        return self.piece_captured != "--"

    def uci(self):
        s = square_name(self.sr, self.sc) + square_name(self.er, self.ec)
        return s + self.promotion.lower() if self.promotion else s

    def __eq__(self, other):
        return (isinstance(other, Move)
                and self.sr == other.sr and self.sc == other.sc
                and self.er == other.er and self.ec == other.ec
                and self.promotion == other.promotion)

    def __hash__(self):
        return hash((self.sr, self.sc, self.er, self.ec, self.promotion))

    def __str__(self):
        return self.uci()

    def __repr__(self):
        return f"Move({self.uci()})"


class GameState:
    def __init__(self, fen=START_FEN):
        self.load_fen(fen)

    # ------------------------------------------------------------------ setup

    def load_fen(self, fen):
        parts = fen.split()
        self.board = []
        for row in parts[0].split("/"):
            squares = []
            for ch in row:
                if ch.isdigit():
                    squares.extend(["--"] * int(ch))
                else:
                    squares.append(("w" if ch.isupper() else "b") + ch.upper())
            self.board.append(squares)

        self.white_to_move = parts[1] == "w"
        rights = parts[2] if len(parts) > 2 else "-"
        self.castling = ((WK if "K" in rights else 0) | (WQ if "Q" in rights else 0)
                         | (BK if "k" in rights else 0) | (BQ if "q" in rights else 0))
        ep = parts[3] if len(parts) > 3 else "-"
        self.ep_square = None if ep == "-" else parse_square(ep)
        self.halfmove_clock = int(parts[4]) if len(parts) > 4 else 0
        self.fullmove = int(parts[5]) if len(parts) > 5 else 1

        self.king_pos = {}
        for r in range(8):
            for c in range(8):
                if self.board[r][c][1] == "K":
                    self.king_pos[self.board[r][c][0]] = (r, c)

        self.move_log = []
        self.state_log = []  # (castling, ep_square, halfmove_clock, hash) before each move
        self.hash = self.compute_hash()
        self.hash_history = [self.hash]

    def compute_hash(self):
        h = 0
        for r in range(8):
            for c in range(8):
                p = self.board[r][c]
                if p != "--":
                    h ^= ZOBRIST_PIECE[p][r][c]
        if not self.white_to_move:
            h ^= ZOBRIST_SIDE
        h ^= ZOBRIST_CASTLE[self.castling]
        if self.ep_square:
            h ^= ZOBRIST_EP[self.ep_square[1]]
        return h

    def to_fen(self):
        rows = []
        for r in range(8):
            s, empty = "", 0
            for c in range(8):
                p = self.board[r][c]
                if p == "--":
                    empty += 1
                    continue
                if empty:
                    s += str(empty)
                    empty = 0
                s += p[1] if p[0] == "w" else p[1].lower()
            rows.append(s + (str(empty) if empty else ""))
        rights = "".join(ch for bit, ch in ((WK, "K"), (WQ, "Q"), (BK, "k"), (BQ, "q"))
                         if self.castling & bit) or "-"
        ep = square_name(*self.ep_square) if self.ep_square else "-"
        side = "w" if self.white_to_move else "b"
        return f"{'/'.join(rows)} {side} {rights} {ep} {self.halfmove_clock} {self.fullmove}"

    def __str__(self):
        lines = []
        for r in range(8):
            row = []
            for p in self.board[r]:
                row.append("." if p == "--" else (p[1] if p[0] == "w" else p[1].lower()))
            lines.append(f"{8 - r}  " + " ".join(row))
        lines.append("")
        lines.append("   a b c d e f g h")
        return "\n".join(lines)

    # ------------------------------------------------------------ make / undo

    def make_move(self, m):
        b = self.board
        self.state_log.append((self.castling, self.ep_square, self.halfmove_clock, self.hash))
        h = self.hash
        pm, pc = m.piece_moved, m.piece_captured

        b[m.sr][m.sc] = "--"
        h ^= ZOBRIST_PIECE[pm][m.sr][m.sc]
        if m.en_passant:
            b[m.sr][m.ec] = "--"  # captured pawn sits beside the moving pawn
            h ^= ZOBRIST_PIECE[pc][m.sr][m.ec]
        elif pc != "--":
            h ^= ZOBRIST_PIECE[pc][m.er][m.ec]

        placed = pm[0] + m.promotion if m.promotion else pm
        b[m.er][m.ec] = placed
        h ^= ZOBRIST_PIECE[placed][m.er][m.ec]

        if pm[1] == "K":
            self.king_pos[pm[0]] = (m.er, m.ec)
            if m.castle:
                row = m.er
                rook_from, rook_to = (7, 5) if m.ec == 6 else (0, 3)
                rook = b[row][rook_from]
                b[row][rook_from] = "--"
                b[row][rook_to] = rook
                h ^= ZOBRIST_PIECE[rook][row][rook_from] ^ ZOBRIST_PIECE[rook][row][rook_to]

        if self.ep_square:
            h ^= ZOBRIST_EP[self.ep_square[1]]
        if pm[1] == "P" and abs(m.sr - m.er) == 2:
            self.ep_square = ((m.sr + m.er) // 2, m.sc)
            h ^= ZOBRIST_EP[m.sc]
        else:
            self.ep_square = None

        h ^= ZOBRIST_CASTLE[self.castling]
        self.castling &= CASTLE_MASK[m.sr][m.sc] & CASTLE_MASK[m.er][m.ec]
        h ^= ZOBRIST_CASTLE[self.castling]

        if pm[1] == "P" or pc != "--":
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1
        if not self.white_to_move:
            self.fullmove += 1
        self.white_to_move = not self.white_to_move
        h ^= ZOBRIST_SIDE

        self.hash = h
        self.move_log.append(m)
        self.hash_history.append(h)

    def undo_move(self):
        m = self.move_log.pop()
        self.hash_history.pop()
        self.castling, self.ep_square, self.halfmove_clock, self.hash = self.state_log.pop()
        self.white_to_move = not self.white_to_move
        if not self.white_to_move:
            self.fullmove -= 1

        b = self.board
        b[m.sr][m.sc] = m.piece_moved
        if m.en_passant:
            b[m.er][m.ec] = "--"
            b[m.sr][m.ec] = m.piece_captured
        else:
            b[m.er][m.ec] = m.piece_captured

        if m.piece_moved[1] == "K":
            self.king_pos[m.piece_moved[0]] = (m.sr, m.sc)
            if m.castle:
                row = m.er
                rook_from, rook_to = (7, 5) if m.ec == 6 else (0, 3)
                b[row][rook_from] = b[row][rook_to]
                b[row][rook_to] = "--"
        return m

    # --------------------------------------------------------------- attacks

    def square_attacked(self, r, c, by):
        """Is square (r, c) attacked by any piece of colour `by`?"""
        b = self.board
        # Pawns: a white pawn attacks upwards, so it sits one row below the target.
        pr = r + 1 if by == "w" else r - 1
        if 0 <= pr < 8:
            pawn = by + "P"
            if (c > 0 and b[pr][c - 1] == pawn) or (c < 7 and b[pr][c + 1] == pawn):
                return True

        knight = by + "N"
        for dr, dc in KNIGHT_DIRS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < 8 and 0 <= cc < 8 and b[rr][cc] == knight:
                return True

        king = by + "K"
        for dr, dc in KING_DIRS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < 8 and 0 <= cc < 8 and b[rr][cc] == king:
                return True

        for dirs, attackers in ((ROOK_DIRS, (by + "R", by + "Q")),
                                (BISHOP_DIRS, (by + "B", by + "Q"))):
            for dr, dc in dirs:
                rr, cc = r + dr, c + dc
                while 0 <= rr < 8 and 0 <= cc < 8:
                    p = b[rr][cc]
                    if p != "--":
                        if p in attackers:
                            return True
                        break
                    rr += dr
                    cc += dc
        return False

    def in_check(self):
        us = "w" if self.white_to_move else "b"
        r, c = self.king_pos[us]
        return self.square_attacked(r, c, "b" if us == "w" else "w")

    # ------------------------------------------------------- move generation

    def pseudo_legal_moves(self, captures_only=False):
        """All moves ignoring whether they leave our own king in check.

        With captures_only=True, returns captures and queen promotions only
        (used by quiescence search).
        """
        moves = []
        b = self.board
        us = "w" if self.white_to_move else "b"
        them = "b" if us == "w" else "w"
        for r in range(8):
            row = b[r]
            for c in range(8):
                p = row[c]
                if p[0] != us:
                    continue
                t = p[1]
                if t == "P":
                    self._pawn_moves(r, c, us, them, moves, captures_only)
                elif t == "N" or t == "K":
                    for dr, dc in (KNIGHT_DIRS if t == "N" else KING_DIRS):
                        rr, cc = r + dr, c + dc
                        if 0 <= rr < 8 and 0 <= cc < 8:
                            target = b[rr][cc]
                            if target[0] == them or (target == "--" and not captures_only):
                                moves.append(Move(r, c, rr, cc, b))
                    if t == "K" and not captures_only:
                        self._castle_moves(r, c, us, them, moves)
                else:
                    dirs = ROOK_DIRS if t == "R" else BISHOP_DIRS if t == "B" else KING_DIRS
                    for dr, dc in dirs:
                        rr, cc = r + dr, c + dc
                        while 0 <= rr < 8 and 0 <= cc < 8:
                            target = b[rr][cc]
                            if target == "--":
                                if not captures_only:
                                    moves.append(Move(r, c, rr, cc, b))
                            else:
                                if target[0] == them:
                                    moves.append(Move(r, c, rr, cc, b))
                                break
                            rr += dr
                            cc += dc
        return moves

    def _pawn_moves(self, r, c, us, them, moves, captures_only):
        b = self.board
        d = -1 if us == "w" else 1
        start_row = 6 if us == "w" else 1
        promo_row = 0 if us == "w" else 7
        nr = r + d

        if b[nr][c] == "--":
            if nr == promo_row:
                self._add_promotions(r, c, nr, c, moves, queen_only=captures_only)
            elif not captures_only:
                moves.append(Move(r, c, nr, c, b))
                if r == start_row and b[r + 2 * d][c] == "--":
                    moves.append(Move(r, c, r + 2 * d, c, b))

        for nc in (c - 1, c + 1):
            if 0 <= nc < 8:
                if b[nr][nc][0] == them:
                    if nr == promo_row:
                        self._add_promotions(r, c, nr, nc, moves, queen_only=captures_only)
                    else:
                        moves.append(Move(r, c, nr, nc, b))
                elif self.ep_square == (nr, nc):
                    moves.append(Move(r, c, nr, nc, b, en_passant=True))

    def _add_promotions(self, r, c, nr, nc, moves, queen_only):
        for piece in ("Q",) if queen_only else ("Q", "R", "B", "N"):
            moves.append(Move(r, c, nr, nc, self.board, promotion=piece))

    def _castle_moves(self, r, c, us, them, moves):
        row, kside, qside = (7, WK, WQ) if us == "w" else (0, BK, BQ)
        if (r, c) != (row, 4) or not self.castling & (kside | qside):
            return
        if self.square_attacked(row, 4, them):
            return  # can't castle out of check
        b = self.board
        if (self.castling & kside and b[row][5] == "--" and b[row][6] == "--"
                and not self.square_attacked(row, 5, them)
                and not self.square_attacked(row, 6, them)):
            moves.append(Move(row, 4, row, 6, b, castle=True))
        if (self.castling & qside and b[row][3] == "--" and b[row][2] == "--" and b[row][1] == "--"
                and not self.square_attacked(row, 3, them)
                and not self.square_attacked(row, 2, them)):
            moves.append(Move(row, 4, row, 2, b, castle=True))

    def get_legal_moves(self):
        us = "w" if self.white_to_move else "b"
        them = "b" if us == "w" else "w"
        legal = []
        for m in self.pseudo_legal_moves():
            self.make_move(m)
            kr, kc = self.king_pos[us]
            if not self.square_attacked(kr, kc, them):
                legal.append(m)
            self.undo_move()
        return legal

    def parse_move(self, text):
        """Turn a UCI string like 'e2e4' or 'e7e8q' into a legal Move, or None."""
        text = text.strip().lower().replace(" ", "").replace("-", "")
        for m in self.get_legal_moves():
            if m.uci() == text:
                return m
        return None

    def san(self, m):
        """Standard Algebraic Notation (e.g. 'Nbd7', 'exd5', 'O-O', 'e8=Q+') for a legal move."""
        if m.castle:
            s = "O-O" if m.ec == 6 else "O-O-O"
        else:
            t = m.piece_moved[1]
            dest = square_name(m.er, m.ec)
            capture = "x" if m.is_capture() else ""
            if t == "P":
                s = (FILES[m.sc] if capture else "") + capture + dest
                if m.promotion:
                    s += "=" + m.promotion
            else:
                # Disambiguate when another piece of the same type can reach the same square.
                rivals = [o for o in self.get_legal_moves()
                          if o.piece_moved == m.piece_moved and (o.er, o.ec) == (m.er, m.ec)
                          and (o.sr, o.sc) != (m.sr, m.sc)]
                hint = ""
                if rivals:
                    if all(o.sc != m.sc for o in rivals):
                        hint = FILES[m.sc]
                    elif all(o.sr != m.sr for o in rivals):
                        hint = str(8 - m.sr)
                    else:
                        hint = square_name(m.sr, m.sc)
                s = t + hint + capture + dest
        self.make_move(m)
        if self.in_check():
            s += "#" if not self.get_legal_moves() else "+"
        self.undo_move()
        return s

    # -------------------------------------------------------------- game end

    def insufficient_material(self):
        others = [p for row in self.board for p in row if p != "--" and p[1] != "K"]
        return not others or (len(others) == 1 and others[0][1] in "NB")

    def game_result(self):
        """None while the game is on, otherwise a description of the result."""
        if not self.get_legal_moves():
            if self.in_check():
                return "0-1 (black mates)" if self.white_to_move else "1-0 (white mates)"
            return "1/2-1/2 (stalemate)"
        if self.halfmove_clock >= 100:
            return "1/2-1/2 (fifty-move rule)"
        if self.hash_history.count(self.hash) >= 3:
            return "1/2-1/2 (threefold repetition)"
        if self.insufficient_material():
            return "1/2-1/2 (insufficient material)"
        return None


def perft(gs, depth):
    """Count leaf nodes of the legal move tree; used to verify move generation."""
    if depth == 0:
        return 1
    moves = gs.get_legal_moves()
    if depth == 1:
        return len(moves)
    total = 0
    for m in moves:
        gs.make_move(m)
        total += perft(gs, depth - 1)
        gs.undo_move()
    return total
