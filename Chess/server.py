"""
Web frontend for the engine. Uses only the Python standard library.

    python3 server.py                  # opens http://localhost:8000
    python3 server.py --port 9000 --no-browser

The game lives in this process; the page in the browser talks to it through a
small JSON API:

    GET  /api/state             current position
    POST /api/new    {color}    new game; color 'w' or 'b' is the human's side
    POST /api/move   {move}     play the human's move in UCI form ('e2e4', 'e7e8q')
    POST /api/engine {time}     let the engine move, thinking up to `time` seconds
    POST /api/stop              make a running engine search move now
    POST /api/undo              take back moves until it's the human's turn again
"""
import argparse
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ChessEngine import GameState, square_name
from ChessAI import Searcher, MATE, MATE_BOUND

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class Game:
    def __init__(self):
        self.lock = threading.Lock()
        self.searcher = Searcher()
        self.reset("w")

    def reset(self, human_color):
        self.gs = GameState()
        self.human_color = human_color
        self.sans = []  # move history in SAN, parallel to gs.move_log
        self.engine_info = None
        self.searcher.new_game()

    def _turn(self):
        return "w" if self.gs.white_to_move else "b"

    def _play(self, move):
        self.sans.append(self.gs.san(move))
        self.gs.make_move(move)

    def human_move(self, text):
        if self._turn() != self.human_color or self.gs.game_result():
            raise ValueError("It is not your turn")
        move = self.gs.parse_move(text)
        if move is None:
            raise ValueError(f"Illegal move: {text}")
        self._play(move)

    def engine_move(self, seconds):
        gs = self.gs
        if self._turn() == self.human_color or gs.game_result():
            return
        info = {}

        def on_iteration(depth, score, nodes, elapsed, pv):
            info.update(depth=depth, score=score, nodes=nodes, time=elapsed, pv=pv)

        move, score = self.searcher.search(gs, time_limit=seconds, on_iteration=on_iteration)
        if move is None:
            return
        white_pov = 1 if gs.white_to_move else -1
        self.engine_info = {
            "depth": info.get("depth", 0),
            "nodes": info.get("nodes", self.searcher.nodes),
            "time": round(info.get("time", 0.0), 2),
            "pv": self._pv_san(info.get("pv") or [move]),
            **self._score_json(info.get("score", score) * white_pov),
        }
        self._play(move)

    def undo(self):
        gs = self.gs
        if not gs.move_log:
            return
        gs.undo_move()
        self.sans.pop()
        while gs.move_log and self._turn() != self.human_color:
            gs.undo_move()
            self.sans.pop()
        self.engine_info = None

    def _pv_san(self, pv):
        out = []
        for m in pv:
            out.append(self.gs.san(m))
            self.gs.make_move(m)
        for _ in pv:
            self.gs.undo_move()
        return out

    @staticmethod
    def _score_json(score):
        """Score from white's point of view: {'cp': 35} or {'mate': 3} / {'mate': -3}."""
        if abs(score) > MATE_BOUND:
            n = (MATE - abs(score) + 1) // 2
            return {"mate": n if score > 0 else -n}
        return {"cp": score}

    def state(self):
        gs = self.gs
        result = None
        text = gs.game_result()
        if text:
            winner = "w" if text.startswith("1-0") else "b" if text.startswith("0-1") else None
            result = {"winner": winner, "reason": text[text.index("(") + 1:-1]}
        check = None
        if gs.in_check():
            check = square_name(*gs.king_pos[self._turn()])
        return {
            "board": [[None if p == "--" else p for p in row] for row in gs.board],
            "turn": self._turn(),
            "human_color": self.human_color,
            "legal_moves": [] if result else [m.uci() for m in gs.get_legal_moves()],
            "last_move": gs.move_log[-1].uci() if gs.move_log else None,
            "check_square": check,
            "san": self.sans,
            "fen": gs.to_fen(),
            "result": result,
            "engine": self.engine_info,
        }


GAME = Game()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            with GAME.lock:
                self._json(GAME.state())
        elif path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            with open(os.path.join(STATIC_DIR, name), "rb") as f:
                self._send(200, f.read(), content_type)
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._json({"error": "bad request body"}, 400)

        if path == "/api/stop":
            # No lock: the search holding the lock is what we want to interrupt.
            GAME.searcher.stop()
            return self._json({"ok": True})

        with GAME.lock:
            try:
                if path == "/api/new":
                    GAME.reset("b" if body.get("color") == "b" else "w")
                elif path == "/api/move":
                    GAME.human_move(str(body.get("move", "")))
                elif path == "/api/engine":
                    GAME.engine_move(min(max(float(body.get("time", 2)), 0.1), 60))
                elif path == "/api/undo":
                    GAME.undo()
                else:
                    return self.send_error(404)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            self._json(GAME.state())

    def _json(self, data, status=200):
        self._send(status, json.dumps(data).encode(), "application/json")

    def _send(self, status, payload, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass  # keep the terminal quiet


def main():
    parser = argparse.ArgumentParser(description="Play against the engine in your browser.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    args = parser.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    url = f"http://localhost:{args.port}"
    print(f"Serving the chess frontend at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
