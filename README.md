# chess-engine
We built a chess engine using UCI Protocol that can compete against other engines.

Pure Python 3, no dependencies.

## Files
- `Chess/ChessEngine.py` – board, FEN, legal move generation (castling, en passant, promotion), Zobrist hashing
- `Chess/ChessAI.py` – evaluation (material + piece-square tables) and search (iterative deepening alpha-beta, transposition table, quiescence, move ordering)
- `Chess/uci.py` – UCI interface for chess GUIs and engine matches
- `Chess/server.py` + `Chess/static/` – web frontend: play against the engine in your browser
- `Chess/ChessMain.py` – play against the engine in the terminal
- `Chess/test_engine.py` – perft and search tests

## Usage
```sh
cd Chess
python3 server.py                 # play in the browser at http://localhost:8000
python3 ChessMain.py              # play in the terminal
python3 uci.py                    # UCI mode (add this as an engine in Cute Chess / Arena)
python3 -m unittest test_engine.py
```
