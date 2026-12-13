"""
UCI (Universal Chess Interface) front end.

Run `python uci.py` and point a chess GUI (Cute Chess, Arena, BanksiaGUI, ...)
at it, or type UCI commands by hand, e.g.:

    uci
    position startpos moves e2e4 e7e5
    go movetime 2000
"""
import sys
import threading

from ChessEngine import GameState, START_FEN, perft
from ChessAI import Searcher, format_score

ENGINE_NAME = "chess-engine"
ENGINE_AUTHOR = "chess-engine authors"


def send(text):
    print(text, flush=True)


def parse_position(tokens):
    """tokens: everything after the word 'position'."""
    if not tokens:
        return GameState()
    if tokens[0] == "startpos":
        fen, rest = START_FEN, tokens[1:]
    elif tokens[0] == "fen":
        fen_parts = []
        rest = tokens[1:]
        while rest and rest[0] != "moves":
            fen_parts.append(rest.pop(0))
        fen = " ".join(fen_parts)
    else:
        return GameState()

    gs = GameState(fen)
    if rest and rest[0] == "moves":
        for text in rest[1:]:
            m = gs.parse_move(text)
            if m is None:
                send(f"info string illegal move {text}")
                break
            gs.make_move(m)
    return gs


def parse_go(tokens):
    params = {}
    i = 0
    while i < len(tokens):
        word = tokens[i]
        if word in ("wtime", "btime", "winc", "binc", "movestogo", "movetime", "depth", "nodes", "mate"):
            if i + 1 < len(tokens):
                params[word] = int(tokens[i + 1])
            i += 2
        else:
            params[word] = True  # infinite, ponder
            i += 1
    return params


def allocate_time(params, white_to_move):
    """Seconds to spend on this move, or None for no limit."""
    if "movetime" in params:
        return max(0.01, params["movetime"] / 1000 - 0.02)
    remaining = params.get("wtime" if white_to_move else "btime")
    if remaining is None:
        return None
    inc = params.get("winc" if white_to_move else "binc", 0)
    moves_to_go = params.get("movestogo", 30)
    budget = remaining / moves_to_go + inc * 0.75
    budget = min(budget, remaining * 0.5)  # never risk flagging
    return max(0.01, (budget - 30) / 1000)


class UCIEngine:
    def __init__(self):
        self.gs = GameState()
        self.searcher = Searcher()
        self.thread = None

    def stop_search(self):
        if self.thread and self.thread.is_alive():
            self.searcher.stop()
            self.thread.join()
        self.thread = None

    def run_search(self, gs, params):
        infinite = params.get("infinite") or params.get("ponder")
        time_limit = None if infinite else allocate_time(params, gs.white_to_move)
        depth = params.get("depth")

        def report(d, score, nodes, seconds, pv):
            ms = int(seconds * 1000)
            nps = int(nodes / seconds) if seconds > 0 else 0
            send(f"info depth {d} score {format_score(score)} nodes {nodes} "
                 f"nps {nps} time {ms} pv {' '.join(m.uci() for m in pv)}")

        move, _ = self.searcher.search(gs, max_depth=depth, time_limit=time_limit, on_iteration=report)
        if infinite:
            # UCI: in infinite mode, bestmove must wait for 'stop'.
            self.searcher.stop_event.wait()
        send(f"bestmove {move.uci() if move else '0000'}")

    def handle(self, line):
        tokens = line.split()
        if not tokens:
            return True
        cmd, args = tokens[0], tokens[1:]

        if cmd == "uci":
            send(f"id name {ENGINE_NAME}")
            send(f"id author {ENGINE_AUTHOR}")
            send("uciok")
        elif cmd == "isready":
            send("readyok")
        elif cmd == "ucinewgame":
            self.stop_search()
            self.gs = GameState()
            self.searcher.new_game()
        elif cmd == "position":
            self.stop_search()
            self.gs = parse_position(args)
        elif cmd == "go":
            self.stop_search()
            params = parse_go(args)
            # Search on a copy so the GUI thread's position is never touched mid-search.
            search_gs = GameState(self.gs.to_fen())
            search_gs.hash_history = list(self.gs.hash_history[:-1]) + search_gs.hash_history
            self.thread = threading.Thread(target=self.run_search, args=(search_gs, params), daemon=True)
            self.thread.start()
        elif cmd == "stop":
            self.stop_search()
        elif cmd == "quit":
            self.stop_search()
            return False
        # Non-standard debugging commands
        elif cmd == "d":
            send(str(self.gs))
            send(f"Fen: {self.gs.to_fen()}")
        elif cmd == "perft" and args:
            gs, total = self.gs, 0
            for m in gs.get_legal_moves():
                gs.make_move(m)
                n = perft(gs, int(args[0]) - 1)
                gs.undo_move()
                send(f"{m.uci()}: {n}")
                total += n
            send(f"\nNodes searched: {total}")
        # Unknown commands (setoption, ponderhit, ...) are ignored, as UCI allows.
        return True


def main():
    engine = UCIEngine()
    for line in sys.stdin:
        if not engine.handle(line.strip()):
            break


if __name__ == "__main__":
    main()
