from dataclasses import dataclass
from datetime import datetime, timezone

import chess
import chess.pgn

VALID_PROMOTIONS = {"q", "r", "b", "n"}


class IllegalMoveError(ValueError):
    pass


@dataclass(frozen=True)
class MoveResult:
    san: str
    uci: str
    fen_after: str
    is_game_over: bool
    result: str | None


def compute_live_clocks(
    white_clock_ms: int,
    black_clock_ms: int,
    clock_running_side: str | None,
    clock_updated_at: datetime | None,
    now: datetime | None = None,
) -> tuple[int, int]:
    w_ms = max(0, white_clock_ms)
    b_ms = max(0, black_clock_ms)

    if clock_running_side in {"WHITE", "BLACK"} and clock_updated_at is not None:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        updated = clock_updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)

        elapsed_ms = max(0, int((current - updated).total_seconds() * 1000))
        if clock_running_side == "WHITE":
            w_ms = max(0, w_ms - elapsed_ms)
        else:
            b_ms = max(0, b_ms - elapsed_ms)

    return w_ms, b_ms


def _normalize_promotion(
    board: chess.Board, from_sq: str, to_sq: str, promotion: str | None
) -> str | None:
    if promotion:
        promo = promotion.strip().lower()[-1]
        if promo not in VALID_PROMOTIONS:
            raise IllegalMoveError(f"Invalid promotion piece: {promotion}")
        return promo

    try:
        piece = board.piece_at(chess.parse_square(from_sq))
    except ValueError:
        return None

    if piece is not None and piece.piece_type == chess.PAWN and to_sq[-1] in {"1", "8"}:
        return "q"

    return None


def apply_move(
    current_fen: str,
    from_sq: str,
    to_sq: str,
    promotion: str | None = None,
) -> MoveResult:
    from_clean = from_sq.strip().lower()
    to_clean = to_sq.strip().lower()

    if len(from_clean) != 2 or len(to_clean) != 2:
        raise IllegalMoveError(f"Invalid square notation: {from_sq} -> {to_sq}")

    try:
        board = chess.Board(current_fen)
    except ValueError as exc:
        raise IllegalMoveError(f"Invalid FEN: {exc}") from exc

    promo = _normalize_promotion(board, from_clean, to_clean, promotion)
    uci_str = f"{from_clean}{to_clean}{promo or ''}"

    try:
        move = board.parse_uci(uci_str)
    except ValueError as exc:
        raise IllegalMoveError(f"Illegal or malformed move: {uci_str}") from exc

    if move not in board.legal_moves:
        raise IllegalMoveError(f"Illegal move: {uci_str}")

    san = board.san(move)
    board.push(move)
    is_game_over = board.is_game_over()

    return MoveResult(
        san=san,
        uci=move.uci(),
        fen_after=board.fen(),
        is_game_over=is_game_over,
        result=board.result() if is_game_over else None,
    )


def build_pgn(
    uci_moves: list[str],
    white_name: str | None = None,
    black_name: str | None = None,
    result: str | None = None,
) -> str:
    game = chess.pgn.Game()
    game.headers["White"] = white_name or "White"
    game.headers["Black"] = black_name or "Black"
    game.headers["Result"] = result or "*"

    node = game
    for uci in uci_moves:
        node = node.add_variation(chess.Move.from_uci(uci))

    return str(game)
