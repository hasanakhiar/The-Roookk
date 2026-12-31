import io
import random
import uuid
from datetime import datetime, timedelta, timezone

import chess
import chess.pgn
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.db import Base, get_db
from app.main import app
from app.models import (
    STARTING_FEN,
    Match,
    MatchStatus,
    Tournament,
    TournamentFormat,
    TournamentParticipant,
    TournamentStatus,
    User,
    UserRole,
)
from app.services.chess_engine import (
    IllegalMoveError,
    apply_move,
    build_pgn,
    compute_live_clocks,
)
from app.ws import match_ws


def _make_seeded_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    match_status: str = MatchStatus.LIVE.value,
    current_fen: str = STARTING_FEN,
    result: str | None = None,
    clock_running_side: str | None = None,
    clock_updated_at: datetime | None = None,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)

    with TestingSessionLocal() as db:
        admin = User(
            username="admin",
            email="admin@fuzz.local",
            password_hash="not-used-here",
            role=UserRole.ADMIN.value,
        )
        db.add(admin)
        db.flush()

        tournament = Tournament(
            name="Fuzz Cup",
            format=TournamentFormat.ROUND_ROBIN.value,
            status=TournamentStatus.ACTIVE.value,
            created_by=admin.id,
        )
        db.add(tournament)
        db.flush()

        white = TournamentParticipant(
            tournament_id=tournament.id,
            display_name="White Fuzz",
            roster_id="1",
        )
        black = TournamentParticipant(
            tournament_id=tournament.id,
            display_name="Black Fuzz",
            roster_id="2",
        )
        db.add_all([white, black])
        db.flush()

        match = Match(
            tournament_id=tournament.id,
            white_participant_id=white.id,
            black_participant_id=black.id,
            round_number=1,
            board_number=1,
            status=match_status,
            result=result,
            current_fen=current_fen,
            pgn="",
            white_clock_ms=600000,
            black_clock_ms=600000,
            clock_running_side=clock_running_side,
            clock_updated_at=clock_updated_at,
        )
        db.add(match)
        db.commit()
        match_id = match.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(match_ws, "SessionLocal", TestingSessionLocal)

    return engine, TestingSessionLocal, match_id


@pytest.fixture()
def live_env(monkeypatch: pytest.MonkeyPatch):
    engine, session_local, match_id = _make_seeded_env(
        monkeypatch, match_status=MatchStatus.LIVE.value
    )
    try:
        with TestClient(app) as client:
            yield client, match_id, session_local
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def pending_env(monkeypatch: pytest.MonkeyPatch):
    engine, session_local, match_id = _make_seeded_env(
        monkeypatch, match_status=MatchStatus.PENDING.value
    )
    try:
        with TestClient(app) as client:
            yield client, match_id
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def finished_env(monkeypatch: pytest.MonkeyPatch):
    engine, session_local, match_id = _make_seeded_env(
        monkeypatch,
        match_status=MatchStatus.FINISHED.value,
        result="0-1",
        current_fen="rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
        clock_running_side=None,
    )
    try:
        with TestClient(app) as client:
            yield client, match_id
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


# ============================================================================
# 1. Fuzz apply_move & build_pgn
# ============================================================================


@pytest.mark.parametrize(
    "bad_fen",
    [
        "",
        "   ",
        "not-a-fen",
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR",  # truncated
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",  # bad turn
        "9/8/8/8/8/8/8/8 w - - 0 1",  # bad rank sum
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e9 0 1",  # bad ep square
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - -1 1",  # neg halfmove
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 0",  # zero fullmove
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR\x00w KQkq - 0 1",  # null byte
        "🔥/8/8/8/8/8/8/8 w - - 0 1",  # unicode
        "A" * 5000,  # oversized
    ],
)
def test_apply_move_malformed_fens_raise_illegal_move_error(bad_fen: str):
    with pytest.raises(IllegalMoveError):
        apply_move(bad_fen, "e2", "e4")


@pytest.mark.parametrize(
    "impossible_fen",
    [
        "8/8/8/8/8/8/8/8 w - - 0 1",  # empty board (no kings)
        "k7/8/8/8/8/8/8/K6K w - - 0 1",  # two white kings
        "k6k/8/8/8/8/8/4P3/4K3 w - - 0 1",  # two black kings
        "4k3/8/8/8/8/8/PPPPPPPP/4K2P w - - 0 1",  # white pawn on rank 1
        "4k2p/8/8/8/8/8/8/4K3 w - - 0 1",  # black pawn on rank 8
        "4k3/8/8/8/8/8/4Q3/4K3 b - - 0 1",  # wait, valid check; skip? No, next one:
        "4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1",  # opponent king in check on mover's turn
    ],
)
def test_apply_move_impossible_fens_rejected(impossible_fen: str):
    board = chess.Board(impossible_fen)
    if board.is_valid():
        pytest.skip("Constructed FEN turned out to be valid in python-chess")

    # Find any pseudo-legal move or fall back to e2e4
    from_sq, to_sq = "e2", "e4"
    for move in board.legal_moves:
        from_sq = chess.square_name(move.from_square)
        to_sq = chess.square_name(move.to_square)
        break

    with pytest.raises(IllegalMoveError):
        apply_move(impossible_fen, from_sq, to_sq)


@pytest.mark.parametrize(
    "bad_from,bad_to,bad_promo",
    [
        ("", "e4", None),
        ("e2", "", None),
        ("", "", None),
        ("   ", "e4", None),
        ("e2", "e", None),
        ("e20", "e4", None),
        ("e\x00", "e4", None),
        ("e2", "\x00\x00", None),
        ("ｅ２", "ｅ４", None),  # fullwidth unicode
        ("é2", "e4", None),  # combining accent
        ("a" * 5000, "b" * 5000, None),
        ("e2", "e4", "x"),
        ("e2", "e4", "k"),
        ("e2", "e4", "p"),
        ("e2", "e4", "\x00"),
        ("e2", "e4", "🔥"),
        ("e2", "e4", "Z" * 1000),
        ("e2", "e4", "q"),  # promotion on non-promotion move
    ],
)
def test_apply_move_malformed_squares_and_promotions(
    bad_from: str, bad_to: str, bad_promo: str | None
):
    with pytest.raises(IllegalMoveError):
        apply_move(STARTING_FEN, bad_from, bad_to, bad_promo)


@pytest.mark.parametrize("ws_promo", [" ", "   ", "\t\n"])
def test_apply_move_whitespace_only_promotion_raises_illegal_move_error(ws_promo: str):
    # Bug check: `_normalize_promotion` does `promotion.strip().lower()[-1]` on truthy
    # whitespace strings, which raises unhandled IndexError instead of IllegalMoveError.
    with pytest.raises(IllegalMoveError):
        apply_move(STARTING_FEN, "e2", "e4", ws_promo)


def test_apply_move_sneaky_promotion_strings_rejected():
    promo_fen = "4k3/P7/8/8/8/8/8/4K3 w - - 0 1"
    # Strings ending in q/r/b/n that are NOT valid piece codes
    for sneaky in ["invalid_q", "queen", "xxxn", "\x00r", "foobarb"]:
        with pytest.raises(IllegalMoveError):
            apply_move(promo_fen, "a7", "a8", sneaky)


def test_apply_move_seeded_random_garbage_fuzz():
    rng = random.Random(42)
    alphabet = "abcdefgh1234567890qrbnkpxzQZ \t\n\x00🔥éｅ２"
    for _ in range(300):
        f = "".join(rng.choices(alphabet, k=rng.randint(0, 8)))
        t = "".join(rng.choices(alphabet, k=rng.randint(0, 8)))
        p = (
            None
            if rng.random() < 0.3
            else "".join(rng.choices(alphabet, k=rng.randint(0, 8)))
        )
        try:
            res = apply_move(STARTING_FEN, f, t, p)
        except IllegalMoveError:
            continue
        # If it succeeded, output must be a genuinely valid legal move from STARTING_FEN
        b = chess.Board(STARTING_FEN)
        m = chess.Move.from_uci(res.uci)
        assert m in b.legal_moves
        assert chess.Board(res.fen_after).is_valid()


@pytest.mark.parametrize(
    "promo_input,expected_suffix",
    [
        ("n", "n"),
        ("b", "b"),
        ("r", "r"),
        ("q", "q"),
        ("N", "n"),
        ("R", "r"),
        ("wN", "n"),
        ("bB", "b"),
        ("wR", "r"),
        (None, "q"),  # auto-promote to queen
        ("", "q"),  # empty string auto-promotes to queen
    ],
)
def test_apply_move_underpromotions_and_prefixed(promo_input, expected_suffix):
    fen = "7k/P7/8/8/8/8/8/4K3 w - - 0 1"
    res = apply_move(fen, "a7", "a8", promo_input)
    assert res.uci == f"a7a8{expected_suffix}"
    assert chess.Board(res.fen_after).piece_at(chess.A8).symbol() == expected_suffix.upper()


def test_apply_move_castling_and_en_passant():
    # White kingside (O-O) and queenside (O-O-O) castling
    castle_fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
    res_oo = apply_move(castle_fen, "e1", "g1")
    assert res_oo.san == "O-O"
    assert res_oo.uci == "e1g1"
    assert chess.Board(res_oo.fen_after).is_valid()

    res_ooo = apply_move(castle_fen, "e1", "c1")
    assert res_ooo.san == "O-O-O"
    assert res_ooo.uci == "e1c1"
    assert chess.Board(res_ooo.fen_after).is_valid()

    # Black castling
    b_castle_fen = "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1"
    assert apply_move(b_castle_fen, "e8", "g8").san == "O-O"
    assert apply_move(b_castle_fen, "e8", "c8").san == "O-O-O"

    # White en passant: e5xd6 e.p.
    fen = STARTING_FEN
    for f, t in [("e2", "e4"), ("a7", "a6"), ("e4", "e5"), ("d7", "d5")]:
        fen = apply_move(fen, f, t).fen_after
    ep_res = apply_move(fen, "e5", "d6")
    assert ep_res.uci == "e5d6"
    assert ep_res.san == "exd6"
    b = chess.Board(ep_res.fen_after)
    assert b.piece_at(chess.D5) is None
    assert b.piece_at(chess.D6) == chess.Piece(chess.PAWN, chess.WHITE)

    # Black en passant: c4xb3 e.p.
    fen = STARTING_FEN
    for f, t in [("a2", "a3"), ("c7", "c5"), ("a3", "a4"), ("c5", "c4"), ("b2", "b4")]:
        fen = apply_move(fen, f, t).fen_after
    b_ep_res = apply_move(fen, "c4", "b3")
    assert b_ep_res.uci == "c4b3"
    assert b_ep_res.san == "cxb3"
    b2 = chess.Board(b_ep_res.fen_after)
    assert b2.piece_at(chess.B4) is None
    assert b2.piece_at(chess.B3) == chess.Piece(chess.PAWN, chess.BLACK)


def test_apply_move_and_build_pgn_80_ply_seeded_playout():
    rng = random.Random(42)
    fen = STARTING_FEN
    uci_moves: list[str] = []
    final_result: str | None = None

    for ply in range(1, 81):
        board = chess.Board(fen)
        legal = list(board.legal_moves)
        if not legal:
            break
        chosen = rng.choice(legal)
        from_sq = chess.square_name(chosen.from_square)
        to_sq = chess.square_name(chosen.to_square)
        promo = chess.piece_symbol(chosen.promotion) if chosen.promotion else None

        res = apply_move(fen, from_sq, to_sq, promo)
        assert res.uci == chosen.uci()
        after_board = chess.Board(res.fen_after)
        assert after_board.is_valid(), f"Invalid FEN at ply {ply}: {res.fen_after}"
        uci_moves.append(res.uci)
        fen = res.fen_after
        if res.is_game_over:
            final_result = res.result
            break

    assert len(uci_moves) >= 1
    pgn = build_pgn(
        uci_moves,
        white_name="Seeded White",
        black_name="Seeded Black",
        result=final_result,
    )
    parsed = chess.pgn.read_game(io.StringIO(pgn))
    assert parsed is not None
    assert parsed.errors == []
    assert parsed.headers["White"] == "Seeded White"
    assert parsed.headers["Black"] == "Seeded Black"
    assert parsed.headers["Result"] == (final_result or "*")

    replayed = [m.uci() for m in parsed.mainline_moves()]
    assert replayed == uci_moves


def test_build_pgn_header_injection_round_trip():
    evil_name = 'Alice"]\n[Event "Injected"]\n[White "'
    pgn = build_pgn(["e2e4", "e7e5"], white_name=evil_name, black_name="Bob", result="*")
    parsed = chess.pgn.read_game(io.StringIO(pgn))
    assert parsed is not None
    assert parsed.errors == []
    assert parsed.headers.get("Event") != "Injected"
    assert "\n" not in parsed.headers["White"]
    assert "\r" not in parsed.headers["White"]
    assert [m.uci() for m in parsed.mainline_moves()] == ["e2e4", "e7e5"]


def test_build_pgn_empty_moves():
    pgn = build_pgn([])
    parsed = chess.pgn.read_game(io.StringIO(pgn))
    assert parsed is not None
    assert parsed.headers["White"] == "White"
    assert parsed.headers["Black"] == "Black"
    assert parsed.headers["Result"] == "*"
    assert list(parsed.mainline_moves()) == []


# ============================================================================
# 2. Fuzz compute_live_clocks
# ============================================================================


def test_compute_live_clocks_edge_cases():
    base = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    # Negative stored clocks clamp to 0
    assert compute_live_clocks(-100, -5000, None, None, base) == (0, 0)
    assert compute_live_clocks(-100, 3000, "WHITE", base - timedelta(seconds=10), base) == (
        0,
        3000,
    )
    assert compute_live_clocks(3000, -999999, "BLACK", base - timedelta(seconds=1), base) == (
        3000,
        0,
    )

    # Clock skew (now < clock_updated_at) must not add time
    assert compute_live_clocks(5000, 5000, "WHITE", base + timedelta(hours=5), base) == (
        5000,
        5000,
    )
    assert compute_live_clocks(5000, 5000, "BLACK", base + timedelta(days=365), base) == (
        5000,
        5000,
    )

    # Naive vs UTC-aware vs offset-aware datetimes
    naive_updated = datetime(2026, 1, 1, 11, 59, 55)  # 5s earlier in UTC
    assert compute_live_clocks(10000, 10000, "WHITE", naive_updated, base) == (5000, 10000)

    naive_now = datetime(2026, 1, 1, 12, 0, 5)  # 5s later in UTC
    assert compute_live_clocks(10000, 10000, "BLACK", base, naive_now) == (10000, 5000)

    plus_530 = timezone(timedelta(hours=5, minutes=30))
    offset_now = base.astimezone(plus_530) + timedelta(seconds=3)
    assert compute_live_clocks(10000, 10000, "WHITE", base, offset_now) == (7000, 10000)

    # Huge elapsed intervals clamp cleanly to 0
    ancient = datetime(1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert compute_live_clocks(600000, 600000, "WHITE", ancient, base) == (0, 600000)
    assert compute_live_clocks(600000, 600000, "BLACK", ancient, base) == (600000, 0)

    # clock_running_side None or invalid values leave clocks unchanged
    for side in [None, "", "white", "black", "BOTH", "   ", "123"]:
        assert compute_live_clocks(
            10000, 20000, side, base - timedelta(seconds=10), base
        ) == (10000, 20000)

    # clock_updated_at None leaves clocks unchanged
    assert compute_live_clocks(10000, 20000, "WHITE", None, base) == (10000, 20000)
    assert compute_live_clocks(10000, 20000, "BLACK", None, base) == (10000, 20000)


def test_compute_live_clocks_seeded_property_fuzz():
    rng = random.Random(42)
    sides = [None, "WHITE", "BLACK", "white", "invalid", ""]
    for _ in range(500):
        w_in = rng.randint(-10_000_000, 10_000_000)
        b_in = rng.randint(-10_000_000, 10_000_000)
        side = rng.choice(sides)
        base_ts = datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc)
        delta_s = rng.uniform(-100_000, 100_000)
        updated = None if rng.random() < 0.2 else base_ts - timedelta(seconds=delta_s)
        if updated is not None and rng.random() < 0.5:
            updated = updated.replace(tzinfo=None)
        now = base_ts if rng.random() < 0.5 else base_ts.replace(tzinfo=None)

        w_out, b_out = compute_live_clocks(w_in, b_in, side, updated, now)
        assert isinstance(w_out, int) and isinstance(b_out, int)
        assert w_out >= 0 and b_out >= 0
        assert w_out <= max(0, w_in)
        assert b_out <= max(0, b_in)
        if side != "WHITE" or updated is None:
            assert w_out == max(0, w_in)
        if side != "BLACK" or updated is None:
            assert b_out == max(0, b_in)


# ============================================================================
# 3. Adversarial WebSocket /ws/match/{match_id}
# ============================================================================


def test_ws_nonexistent_uuid_closes_4404(live_env):
    client, _match_id, _ = live_env
    missing = uuid.uuid4()
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/ws/match/{missing}") as ws:
            ws.receive_json()
    assert exc_info.value.code == 4404


@pytest.mark.parametrize("bad_id", ["not-a-uuid", "12345", "'; DROP TABLE matches; --"])
def test_ws_malformed_uuid_rejected(live_env, bad_id: str):
    client, _match_id, _ = live_env
    with pytest.raises((WebSocketDisconnect, Exception)) as exc_info:
        with client.websocket_connect(f"/ws/match/{bad_id}") as ws:
            ws.receive_json()
    assert exc_info.value is not None


def test_ws_non_json_text_and_json_non_objects(live_env):
    client, match_id, _ = live_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        # Non-JSON text frame
        ws.send_text("not json{")
        err = ws.receive_json()
        assert err["type"] == "move_error"

        # JSON array
        ws.send_text("[]")
        err = ws.receive_json()
        assert err["type"] == "move_error"

        # JSON primitives
        for raw in ["42", '"hi"', "null", "true"]:
            ws.send_text(raw)
            err = ws.receive_json()
            assert err["type"] == "move_error"

        # Connection must still be healthy and accept a valid move afterwards
        ws.send_json({"type": "submit_move", "payload": {"from": "e2", "to": "e4"}})
        ok = ws.receive_json()
        assert ok["type"] == "move_applied"


@pytest.mark.parametrize("binary_payload", [b"\x00\x01", b"\xff\xfe\xfd"])
def test_ws_binary_frame_handled_gracefully(live_env, binary_payload: bytes):
    client, match_id, _ = live_env
    # Bug check: Starlette's receive_json(mode="text") raises KeyError("text") on binary
    # frames, which is NOT caught by `except ValueError:` in match_ws.py.
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_bytes(binary_payload)
        err = ws.receive_json()
        assert err["type"] == "move_error"


@pytest.mark.parametrize(
    "bad_payload",
    [
        "oops",
        123,
        None,
        [],
        False,
        0,
        "",
    ],
)
def test_ws_wrong_type_payload_rejected_as_non_object(live_env, bad_payload):
    client, match_id, _ = live_env
    # Bug check: `payload = data.get("payload") or {}` silently coerces falsy non-dict
    # values (None, [], False, 0, "") to {} instead of returning "Message payload must be an object".
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_json({"type": "submit_move", "payload": bad_payload})
        err = ws.receive_json()
        assert err["type"] == "move_error"
        assert err["payload"]["message"] == "Message payload must be an object"


def test_ws_missing_payload_and_unknown_events(live_env):
    client, match_id, _ = live_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        # Missing payload key on submit_move
        ws.send_json({"type": "submit_move"})
        err = ws.receive_json()
        assert err["type"] == "move_error"

        # Unknown event types
        for ev in ["unknown_event", "", None, 999, "x" * 2000]:
            ws.send_json({"type": ev, "payload": {}})
            err = ws.receive_json()
            assert err["type"] == "move_error"
            assert "Unknown event type" in err["payload"]["message"]


@pytest.mark.parametrize(
    "bad_move_payload",
    [
        {},
        {"from": "e2"},
        {"to": "e4"},
        {"from": 123, "to": "e4"},
        {"from": "e2", "to": ["e4"]},
        {"from": "e2", "to": "e4", "promotion": 42},
        {"from": "e2", "to": "e4", "source": "HACKED"},
        {"from": "e2", "to": "e4", "token": ["bad"]},
        {"from": None, "to": None},
        {"from": "a" * 50000, "to": "b" * 50000, "token": "t" * 50000},
        {"from": "e2", "to": "e4", "promotion": "q" * 10000},
    ],
)
def test_ws_submit_move_malformed_fields(live_env, bad_move_payload: dict):
    client, match_id, _ = live_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_json({"type": "submit_move", "payload": bad_move_payload})
        err = ws.receive_json()
        assert err["type"] == "move_error"


def test_ws_submit_move_whitespace_promotion_does_not_crash_ws(live_env):
    client, match_id, _ = live_env
    # Bug check: whitespace-only promotion crashes `_normalize_promotion` with IndexError
    # and tears down the entire WebSocket connection.
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_json(
            {
                "type": "submit_move",
                "payload": {"from": "e2", "to": "e4", "promotion": "   "},
            }
        )
        err = ws.receive_json()
        assert err["type"] == "move_error"


def test_ws_submit_move_and_clock_tap_on_pending_match(pending_env):
    client, match_id = pending_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        state = ws.receive_json()
        assert state["type"] == "match_state"
        assert state["payload"]["status"] == "PENDING"

        ws.send_json({"type": "submit_move", "payload": {"from": "e2", "to": "e4"}})
        err1 = ws.receive_json()
        assert err1["type"] == "move_error"
        assert "not live" in err1["payload"]["message"].lower()

        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE"}})
        err2 = ws.receive_json()
        assert err2["type"] == "move_error"
        assert "not live" in err2["payload"]["message"].lower()


def test_ws_submit_move_and_clock_tap_on_finished_match(finished_env):
    client, match_id = finished_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        state = ws.receive_json()
        assert state["type"] == "match_state"
        assert state["payload"]["status"] == "FINISHED"

        ws.send_json({"type": "submit_move", "payload": {"from": "e2", "to": "e4"}})
        err1 = ws.receive_json()
        assert err1["type"] == "move_error"
        assert "not live" in err1["payload"]["message"].lower()

        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE"}})
        err2 = ws.receive_json()
        assert err2["type"] == "move_error"
        assert "not live" in err2["payload"]["message"].lower()


def test_ws_fools_mate_checkmate_stops_clock_and_rejects_further_moves(live_env):
    client, match_id, _ = live_env
    fools_mate = [
        ("f2", "f3", "f3"),
        ("e7", "e5", "e5"),
        ("g2", "g4", "g4"),
        ("d8", "h4", "Qh4#"),
    ]
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        # Start White's clock so we verify checkmate stops it
        ws.send_json({"type": "clock_tap", "payload": {"side": "BLACK"}})
        sync = ws.receive_json()
        assert sync["type"] == "clock_sync"
        assert sync["payload"]["clock_running_side"] == "WHITE"

        last_msg = None
        for f, t, expected_san in fools_mate:
            ws.send_json({"type": "submit_move", "payload": {"from": f, "to": t}})
            last_msg = ws.receive_json()
            assert last_msg["type"] == "move_applied"
            assert last_msg["payload"]["san"] == expected_san

        assert last_msg is not None
        assert last_msg["payload"]["status"] == "FINISHED"
        assert last_msg["payload"]["result"] == "0-1"

        # Verify persisted state has clock stopped
        persisted = client.get(f"/api/matches/{match_id}").json()
        assert persisted["status"] == "FINISHED"
        assert persisted["result"] == "0-1"
        assert persisted["clock_running_side"] is None
        assert len(persisted["moves"]) == 4

        # Subsequent move & clock tap must be rejected
        ws.send_json({"type": "submit_move", "payload": {"from": "a2", "to": "a3"}})
        err = ws.receive_json()
        assert err["type"] == "move_error"
        assert "not live" in err["payload"]["message"].lower()

        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE"}})
        err2 = ws.receive_json()
        assert err2["type"] == "move_error"


def test_ws_allow_dev_ws_tokens_false_enforced_for_submit_move_and_clock_tap(
    live_env, monkeypatch: pytest.MonkeyPatch
):
    client, match_id, _ = live_env
    monkeypatch.setattr(settings, "allow_dev_ws_tokens", False)

    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        # submit_move without token must be rejected
        ws.send_json(
            {
                "type": "submit_move",
                "payload": {"from": "e2", "to": "e4", "token": ""},
            }
        )
        err_move = ws.receive_json()
        assert err_move["type"] == "move_error"
        assert "token" in err_move["payload"]["message"].lower()

        # clock_tap without token must ALSO be rejected
        # Bug check: `_handle_clock_tap` completely omits the allow_dev_ws_tokens check!
        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE", "token": ""}})
        err_tap = ws.receive_json()
        assert err_tap["type"] == "move_error"
        assert "token" in err_tap["payload"]["message"].lower()


def test_ws_allow_dev_ws_tokens_false_rejects_whitespace_token(
    live_env, monkeypatch: pytest.MonkeyPatch
):
    client, match_id, _ = live_env
    monkeypatch.setattr(settings, "allow_dev_ws_tokens", False)

    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_json(
            {
                "type": "submit_move",
                "payload": {"from": "e2", "to": "e4", "token": "   "},
            }
        )
        err = ws.receive_json()
        assert err["type"] == "move_error"
        assert "token" in err["payload"]["message"].lower()


def test_ws_multi_client_fanout_with_mid_room_disconnect(live_env):
    client, match_id, _ = live_env

    with (
        client.websocket_connect(f"/ws/match/{match_id}") as ws_a,
        client.websocket_connect(f"/ws/match/{match_id}") as ws_b,
    ):
        assert ws_a.receive_json()["type"] == "match_state"
        assert ws_b.receive_json()["type"] == "match_state"

        # 3rd client connects and disconnects abruptly before the move
        with client.websocket_connect(f"/ws/match/{match_id}") as ws_c:
            assert ws_c.receive_json()["type"] == "match_state"
            ws_c.close(code=1001)

        ws_a.send_json({"type": "submit_move", "payload": {"from": "d2", "to": "d4"}})
        msg_a = ws_a.receive_json()
        msg_b = ws_b.receive_json()
        assert msg_a["type"] == "move_applied"
        assert msg_b["type"] == "move_applied"
        assert msg_a["payload"]["uci"] == "d2d4"
        assert msg_b["payload"]["uci"] == "d2d4"


def test_ws_clock_tap_edge_cases(live_env):
    client, match_id, _ = live_env
    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        # Invalid sides
        for bad_side in ["", "RED", None, 123, ["WHITE"], " WHITE ", "w"]:
            ws.send_json({"type": "clock_tap", "payload": {"side": bad_side}})
            err = ws.receive_json()
            assert err["type"] == "move_error"

        # Lowercase side "white" — code calls .upper(), normalizing it to WHITE
        ws.send_json({"type": "clock_tap", "payload": {"side": "white"}})
        sync = ws.receive_json()
        assert sync["type"] == "clock_sync"
        assert sync["payload"]["clock_running_side"] == "BLACK"

        # Out-of-turn double tap (WHITE already yielded to BLACK)
        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE"}})
        err = ws.receive_json()
        assert err["type"] == "move_error"

        # Rapid alternating taps (20 taps)
        expected_active = "BLACK"
        for _ in range(20):
            ws.send_json({"type": "clock_tap", "payload": {"side": expected_active}})
            s = ws.receive_json()
            assert s["type"] == "clock_sync"
            next_active = "WHITE" if expected_active == "BLACK" else "BLACK"
            assert s["payload"]["clock_running_side"] == next_active
            assert s["payload"]["white_clock_ms"] >= 0
            assert s["payload"]["black_clock_ms"] >= 0
            expected_active = next_active
