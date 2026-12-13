"""
Evaluation and search.

Search: iterative deepening negamax with alpha-beta pruning, a transposition
table, check extensions, quiescence search, and move ordering (TT move,
MVV-LVA captures, killer moves, history heuristic).

Evaluation: material + piece-square tables, with the king table blended
between middlegame and endgame by how much material is left.
"""
import threading
import time

MATE = 100_000
MATE_BOUND = MATE - 1000  # scores beyond this are "mate in N"
INF = 10 ** 9

PIECE_VALUES = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}
ORDER_VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 10}
PHASE_WEIGHTS = {"P": 0, "N": 1, "B": 1, "R": 2, "Q": 4}
MAX_PHASE = 24


def _table(values):
    return [values[i * 8:(i + 1) * 8] for i in range(8)]


# Piece-square tables from white's point of view: row 0 = rank 8, row 7 = rank 1.
# Black pieces read them mirrored (row 7 - r).
PST = {
    "P": _table([
        0, 0, 0, 0, 0, 0, 0, 0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
        5, 5, 10, 25, 25, 10, 5, 5,
        0, 0, 0, 20, 20, 0, 0, 0,
        5, -5, -10, 0, 0, -10, -5, 5,
        5, 10, 10, -20, -20, 10, 10, 5,
        0, 0, 0, 0, 0, 0, 0, 0]),
    "N": _table([
        -50, -40, -30, -30, -30, -30, -40, -50,
        -40, -20, 0, 0, 0, 0, -20, -40,
        -30, 0, 10, 15, 15, 10, 0, -30,
        -30, 5, 15, 20, 20, 15, 5, -30,
        -30, 0, 15, 20, 20, 15, 0, -30,
        -30, 5, 10, 15, 15, 10, 5, -30,
        -40, -20, 0, 5, 5, 0, -20, -40,
        -50, -40, -30, -30, -30, -30, -40, -50]),
    "B": _table([
        -20, -10, -10, -10, -10, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 10, 10, 5, 0, -10,
        -10, 5, 5, 10, 10, 5, 5, -10,
        -10, 0, 10, 10, 10, 10, 0, -10,
        -10, 10, 10, 10, 10, 10, 10, -10,
        -10, 5, 0, 0, 0, 0, 5, -10,
        -20, -10, -10, -10, -10, -10, -10, -20]),
    "R": _table([
        0, 0, 0, 0, 0, 0, 0, 0,
        5, 10, 10, 10, 10, 10, 10, 5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        0, 0, 0, 5, 5, 0, 0, 0]),
    "Q": _table([
        -20, -10, -10, -5, -5, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 5, 5, 5, 0, -10,
        -5, 0, 5, 5, 5, 5, 0, -5,
        0, 0, 5, 5, 5, 5, 0, -5,
        -10, 5, 5, 5, 5, 5, 0, -10,
        -10, 0, 5, 0, 0, 0, 0, -10,
        -20, -10, -10, -5, -5, -10, -10, -20]),
}
KING_MG = _table([
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20])
KING_EG = _table([
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10, 0, 0, -10, -20, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -30, 0, 0, 0, 0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50])


def evaluate(gs):
    """Static evaluation in centipawns from the side to move's point of view."""
    score = king_mg = king_eg = phase = 0
    white_bishops = black_bishops = 0
    for r, row in enumerate(gs.board):
        for c, p in enumerate(row):
            if p == "--":
                continue
            t = p[1]
            if p[0] == "w":
                rr, sign = r, 1
            else:
                rr, sign = 7 - r, -1
            if t == "K":
                king_mg += sign * KING_MG[rr][c]
                king_eg += sign * KING_EG[rr][c]
                continue
            score += sign * (PIECE_VALUES[t] + PST[t][rr][c])
            phase += PHASE_WEIGHTS[t]
            if t == "B":
                if sign == 1:
                    white_bishops += 1
                else:
                    black_bishops += 1
    phase = min(phase, MAX_PHASE)
    score += (king_mg * phase + king_eg * (MAX_PHASE - phase)) // MAX_PHASE
    if white_bishops >= 2:
        score += 30
    if black_bishops >= 2:
        score -= 30
    return score if gs.white_to_move else -score


# Transposition table entry flags
EXACT, LOWER, UPPER = 0, 1, 2


class SearchStopped(Exception):
    pass


def _score_to_tt(score, ply):
    # Store mate scores relative to this node, not the root.
    if score > MATE_BOUND:
        return score + ply
    if score < -MATE_BOUND:
        return score - ply
    return score


def _score_from_tt(score, ply):
    if score > MATE_BOUND:
        return score - ply
    if score < -MATE_BOUND:
        return score + ply
    return score


def format_score(score):
    """UCI-style score string: 'cp 34' or 'mate 3' / 'mate -2'."""
    if score > MATE_BOUND:
        return f"mate {(MATE - score + 1) // 2}"
    if score < -MATE_BOUND:
        return f"mate -{(MATE + score) // 2}"
    return f"cp {score}"


class Searcher:
    MAX_PLY = 128
    TT_MAX_ENTRIES = 2_000_000

    def __init__(self):
        self.tt = {}
        self.stop_event = threading.Event()
        self.nodes = 0

    def new_game(self):
        self.tt.clear()

    def search(self, gs, max_depth=None, time_limit=None, on_iteration=None):
        """Find the best move.

        max_depth: stop after this many plies (default: unlimited).
        time_limit: seconds; the search is aborted when it runs out.
        on_iteration: called as on_iteration(depth, score, nodes, seconds, pv)
                      after each completed depth.
        Returns (best_move, score). best_move is None if there are no legal moves.
        """
        self.stop_event.clear()
        self.nodes = 0
        self.start_time = time.time()
        self.deadline = self.start_time + time_limit if time_limit else None
        self.killers = [[None, None] for _ in range(self.MAX_PLY + 1)]
        self.history = {}
        if len(self.tt) > self.TT_MAX_ENTRIES:
            self.tt.clear()

        root_moves = gs.get_legal_moves()
        if not root_moves:
            return None, (-MATE if gs.in_check() else 0)

        entry = self.tt.get(gs.hash)
        self._order(root_moves, entry[3] if entry else None, 0)

        best_move, best_score = root_moves[0], 0
        log_len = len(gs.move_log)
        depth = 0
        while max_depth is None or depth < max_depth:
            depth += 1
            if depth > self.MAX_PLY // 2:
                break
            try:
                score, move = self._search_root(gs, depth, root_moves)
            except SearchStopped:
                # Put the board back exactly as we found it.
                while len(gs.move_log) > log_len:
                    gs.undo_move()
                break
            best_move, best_score = move, score
            # Search the best move first in the next iteration.
            root_moves.remove(move)
            root_moves.insert(0, move)

            elapsed = time.time() - self.start_time
            if on_iteration:
                on_iteration(depth, score, self.nodes, elapsed, self.principal_variation(gs, depth))
            if abs(score) > MATE_BOUND or len(root_moves) == 1:
                break
            # The next depth usually takes several times longer; don't start
            # it if we've already used half of our time.
            if self.deadline and elapsed > (self.deadline - self.start_time) * 0.5:
                break
        return best_move, best_score

    def stop(self):
        self.stop_event.set()

    # ----------------------------------------------------------- internals

    def _check_time(self):
        if self.stop_event.is_set() or (self.deadline and time.time() >= self.deadline):
            raise SearchStopped()

    def _search_root(self, gs, depth, moves):
        alpha, beta = -INF, INF
        best_score, best_move = -INF, moves[0]
        for m in moves:
            gs.make_move(m)
            score = -self._negamax(gs, depth - 1, -beta, -alpha, 1)
            gs.undo_move()
            if score > best_score:
                best_score, best_move = score, m
            if score > alpha:
                alpha = score
        self.tt[gs.hash] = (depth, EXACT, _score_to_tt(best_score, 0), best_move)
        return best_score, best_move

    def _is_repetition(self, gs):
        hist = gs.hash_history
        n = len(hist)
        # Only positions since the last capture/pawn move can repeat,
        # and only those with the same side to move (every 2nd ply).
        oldest = max(0, n - 1 - gs.halfmove_clock)
        for i in range(n - 3, oldest - 1, -2):
            if hist[i] == gs.hash:
                return True
        return False

    def _negamax(self, gs, depth, alpha, beta, ply):
        self.nodes += 1
        if self.nodes & 1023 == 0:
            self._check_time()

        if gs.halfmove_clock >= 100 or self._is_repetition(gs):
            return 0
        if ply >= self.MAX_PLY:
            return evaluate(gs)

        in_check = gs.in_check()
        if in_check:
            depth += 1  # check extension: don't stop searching in the middle of a check
        if depth <= 0:
            return self._quiesce(gs, alpha, beta, ply)

        alpha_orig = alpha
        tt_move = None
        entry = self.tt.get(gs.hash)
        if entry:
            e_depth, flag, e_score, tt_move = entry
            if e_depth >= depth:
                e_score = _score_from_tt(e_score, ply)
                if flag == EXACT:
                    return e_score
                if flag == LOWER and e_score >= beta:
                    return e_score
                if flag == UPPER and e_score <= alpha:
                    return e_score

        us = "w" if gs.white_to_move else "b"
        them = "b" if us == "w" else "w"
        moves = gs.pseudo_legal_moves()
        self._order(moves, tt_move, ply)

        best_score, best_move, legal = -INF, None, 0
        for m in moves:
            gs.make_move(m)
            kr, kc = gs.king_pos[us]
            if gs.square_attacked(kr, kc, them):
                gs.undo_move()
                continue
            legal += 1
            score = -self._negamax(gs, depth - 1, -beta, -alpha, ply + 1)
            gs.undo_move()

            if score > best_score:
                best_score, best_move = score, m
            if score > alpha:
                alpha = score
            if alpha >= beta:
                if m.piece_captured == "--":
                    killers = self.killers[ply]
                    if killers[0] != m:
                        killers[1] = killers[0]
                        killers[0] = m
                    key = (m.piece_moved, m.er, m.ec)
                    self.history[key] = self.history.get(key, 0) + depth * depth
                break

        if legal == 0:
            return -MATE + ply if in_check else 0  # checkmate or stalemate

        if best_score <= alpha_orig:
            flag = UPPER
        elif best_score >= beta:
            flag = LOWER
        else:
            flag = EXACT
        self.tt[gs.hash] = (depth, flag, _score_to_tt(best_score, ply), best_move)
        return best_score

    def _quiesce(self, gs, alpha, beta, ply):
        """Search captures only, so we never evaluate in the middle of an exchange."""
        self.nodes += 1
        if self.nodes & 1023 == 0:
            self._check_time()

        stand_pat = evaluate(gs)
        if stand_pat >= beta or ply >= self.MAX_PLY:
            return stand_pat
        if stand_pat > alpha:
            alpha = stand_pat

        us = "w" if gs.white_to_move else "b"
        them = "b" if us == "w" else "w"
        moves = gs.pseudo_legal_moves(captures_only=True)
        moves.sort(key=self._mvv_lva, reverse=True)
        for m in moves:
            # Delta pruning: even winning this piece for free can't raise alpha.
            gain = PIECE_VALUES[m.piece_captured[1]] if m.piece_captured != "--" else 0
            if m.promotion:
                gain += PIECE_VALUES["Q"] - PIECE_VALUES["P"]
            if stand_pat + gain + 200 < alpha:
                continue
            gs.make_move(m)
            kr, kc = gs.king_pos[us]
            if gs.square_attacked(kr, kc, them):
                gs.undo_move()
                continue
            score = -self._quiesce(gs, -beta, -alpha, ply + 1)
            gs.undo_move()
            if score >= beta:
                return score
            if score > alpha:
                alpha = score
        return alpha

    @staticmethod
    def _mvv_lva(m):
        # Most Valuable Victim, Least Valuable Attacker.
        victim = ORDER_VALUES[m.piece_captured[1]] if m.piece_captured != "--" else 0
        promo = 9 if m.promotion else 0
        return 10 * (victim + promo) - ORDER_VALUES[m.piece_moved[1]]

    def _order(self, moves, tt_move, ply):
        killers = self.killers[ply] if ply <= self.MAX_PLY else (None, None)
        history = self.history

        def key(m):
            if tt_move is not None and m == tt_move:
                return 10_000_000
            if m.piece_captured != "--" or m.promotion:
                return 1_000_000 + self._mvv_lva(m)
            if m == killers[0]:
                return 900_000
            if m == killers[1]:
                return 800_000
            return history.get((m.piece_moved, m.er, m.ec), 0)

        moves.sort(key=key, reverse=True)

    def principal_variation(self, gs, max_len):
        """Follow best moves through the transposition table."""
        pv = []
        seen = set()
        for _ in range(max_len):
            entry = self.tt.get(gs.hash)
            if not entry or entry[3] is None or gs.hash in seen:
                break
            seen.add(gs.hash)
            legal = gs.get_legal_moves()
            if entry[3] not in legal:
                break
            m = legal[legal.index(entry[3])]
            pv.append(m)
            gs.make_move(m)
        for _ in pv:
            gs.undo_move()
        return pv
