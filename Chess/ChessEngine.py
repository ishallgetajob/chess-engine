
import chess

board = chess.Board()

# Convert chess pieces into our naming convention
def get_piece_name(piece):

    if piece is None:
        return "--"

    color = "w" if piece.color == chess.WHITE else "b"

    piece_names = {
        chess.PAWN: "P",
        chess.ROOK: "R",
        chess.KNIGHT: "N",
        chess.BISHOP: "B",
        chess.QUEEN: "Q",
        chess.KING: "K"
    }

    return color + piece_names[piece.piece_type]


# Display board using our naming convention
print("Current Chess Board:\n")

for rank in range(7, -1, -1):
    for file in range(8):
        square = chess.square(file, rank)
        piece = board.piece_at(square)

        print(get_piece_name(piece), end="  ")

    print()
