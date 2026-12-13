# This file handles user input and displays the current state of the board.
# Play against the engine in the terminal:  python ChessMain.py
import sys

from ChessEngine import GameState
from ChessAI import Searcher, format_score

THINK_SECONDS = 3.0

HELP = """Enter moves in UCI format: e2e4, g1f3, e1g1 (castling), e7e8q (promotion).
Other commands: moves, undo, fen, help, quit"""


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        sys.exit(0)


def main():
    gs = GameState()
    searcher = Searcher()

    choice = ask("Play as (w)hite or (b)lack? [w] ").lower()
    human_is_white = not choice.startswith("b")
    print(HELP)

    while True:
        print()
        print(gs)
        print()
        result = gs.game_result()
        if result:
            print("Game over:", result)
            break

        if gs.white_to_move == human_is_white:
            if gs.in_check():
                print("You are in check!")
            text = ask("Your move: ").lower()
            if text in ("quit", "exit", "q"):
                break
            if text == "help":
                print(HELP)
            elif text == "moves":
                print(" ".join(sorted(m.uci() for m in gs.get_legal_moves())))
            elif text == "fen":
                print(gs.to_fen())
            elif text == "undo":
                # Take back the engine's reply and your own move.
                for _ in range(2):
                    if gs.move_log:
                        gs.undo_move()
            else:
                move = gs.parse_move(text)
                if move is None:
                    print(f"'{text}' is not a legal move. Type 'moves' to list legal moves.")
                else:
                    gs.make_move(move)
        else:
            print("Engine is thinking...")

            def report(depth, score, nodes, seconds, pv):
                print(f"  depth {depth:2d}  score {format_score(score):>9}  "
                      f"nodes {nodes:8d}  {seconds:5.1f}s  pv {' '.join(m.uci() for m in pv[:6])}")

            move, _ = searcher.search(gs, time_limit=THINK_SECONDS, on_iteration=report)
            print(f"Engine plays {move.uci()}")
            gs.make_move(move)


if __name__ == "__main__":
    main()
