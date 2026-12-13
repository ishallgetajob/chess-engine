"""
Tests for move generation and search.  Run from the Chess folder:

    python -m unittest test_engine.py

Perft counts come from https://www.chessprogramming.org/Perft_Results.
If move generation has any bug (castling, en passant, promotion, pins...)
these numbers will be off.
"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ChessEngine import GameState, START_FEN, perft  # noqa: E402
from ChessAI import Searcher, MATE_BOUND  # noqa: E402

PERFT_POSITIONS = [
    (START_FEN, [20, 400, 8902]),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039, 97862]),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486, 62379]),
]


class TestMoveGeneration(unittest.TestCase):
    def test_perft(self):
        for fen, counts in PERFT_POSITIONS:
            gs = GameState(fen)
            for depth, expected in enumerate(counts, start=1):
                with self.subTest(fen=fen, depth=depth):
                    self.assertEqual(perft(gs, depth), expected)
            self.assertEqual(gs.to_fen(), fen, "board not restored after perft")

    def test_incremental_hash_matches_full_recompute(self):
        rng = random.Random(1)
        for _ in range(20):
            gs = GameState()
            for _ in range(60):
                moves = gs.get_legal_moves()
                if not moves:
                    break
                gs.make_move(rng.choice(moves))
                self.assertEqual(gs.hash, gs.compute_hash())
            while gs.move_log:
                gs.undo_move()
                self.assertEqual(gs.hash, gs.compute_hash())
            self.assertEqual(gs.to_fen(), START_FEN)

    def test_fen_round_trip(self):
        for fen, _ in PERFT_POSITIONS:
            self.assertEqual(GameState(fen).to_fen(), fen)


class TestSearch(unittest.TestCase):
    def best(self, fen, depth=4):
        move, score = Searcher().search(GameState(fen), max_depth=depth)
        return move.uci(), score

    def test_back_rank_mate_in_one(self):
        move, score = self.best("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
        self.assertEqual(move, "a1a8")
        self.assertGreater(score, MATE_BOUND)

    def test_scholars_mate(self):
        fen = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 2 3"
        move, _ = self.best(fen)
        self.assertEqual(move, "h5f7")

    def test_takes_free_queen(self):
        move, _ = self.best("4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1", depth=3)
        self.assertEqual(move, "e4d5")

    def test_mate_in_two(self):
        # 1. Qd8+ Rxd8 2. Rxd8#
        fen = "r5k1/5ppp/8/8/8/8/3Q1PPP/3R2K1 w - - 0 1"
        _, score = self.best(fen, depth=5)
        self.assertGreater(score, MATE_BOUND)

    def test_no_moves_when_checkmated(self):
        gs = GameState("R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1")
        self.assertEqual(Searcher().search(gs, max_depth=2)[0], None)
        self.assertIn("mates", gs.game_result())


if __name__ == "__main__":
    unittest.main()
