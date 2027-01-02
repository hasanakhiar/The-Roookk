import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
from app.ws import match_ws


@pytest.fixture()
def client_and_match_id(monkeypatch: pytest.MonkeyPatch):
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
            email="admin@test.local",
            password_hash="not-used-here",
            role=UserRole.ADMIN.value,
        )
        db.add(admin)
        db.flush()

        tournament = Tournament(
            name="Test Cup",
            format=TournamentFormat.ROUND_ROBIN.value,
            status=TournamentStatus.ACTIVE.value,
            created_by=admin.id,
        )
        db.add(tournament)
        db.flush()

        white = TournamentParticipant(
            tournament_id=tournament.id,
            display_name="White Player",
            roster_id="1",
        )
        black = TournamentParticipant(
            tournament_id=tournament.id,
            display_name="Black Player",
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
            status=MatchStatus.LIVE.value,
            current_fen=STARTING_FEN,
            pgn="",
            white_clock_ms=600000,
            black_clock_ms=600000,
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

    try:
        with TestClient(app) as client:
            yield client, match_id
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_get_match_ok_and_404(client_and_match_id):
    client, match_id = client_and_match_id

    res_ok = client.get(f"/api/matches/{match_id}")
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["fen"] == STARTING_FEN
    assert body["white_name"] == "White Player"
    assert body["black_name"] == "Black Player"
    assert body["moves"] == []

    res_404 = client.get(f"/api/matches/{uuid.uuid4()}")
    assert res_404.status_code == 404


def test_ws_dual_client_move_sync_and_persistence(client_and_match_id):
    client, match_id = client_and_match_id

    with (
        client.websocket_connect(f"/ws/match/{match_id}") as ws_a,
        client.websocket_connect(f"/ws/match/{match_id}") as ws_b,
    ):
        state_a = ws_a.receive_json()
        state_b = ws_b.receive_json()
        assert state_a["type"] == "match_state"
        assert state_b["type"] == "match_state"

        ws_a.send_json(
            {
                "type": "submit_move",
                "payload": {
                    "from": "e2",
                    "to": "e4",
                    "source": "MANUAL_FIX",
                    "token": "",
                },
            }
        )

        msg_a = ws_a.receive_json()
        msg_b = ws_b.receive_json()
        assert msg_a["type"] == "move_applied"
        assert msg_b["type"] == "move_applied"
        assert msg_a["payload"]["san"] == "e4"
        assert msg_b["payload"]["uci"] == "e2e4"
        assert msg_a["payload"]["fen"] == msg_b["payload"]["fen"]

    persisted = client.get(f"/api/matches/{match_id}").json()
    assert len(persisted["moves"]) == 1
    assert persisted["moves"][0]["san"] == "e4"
    assert "1. e4" in persisted["pgn"]
    assert persisted["fen"] != STARTING_FEN


def test_ws_illegal_move_rejected_with_move_error(client_and_match_id):
    client, match_id = client_and_match_id

    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        ws.send_json(
            {
                "type": "submit_move",
                "payload": {
                    "from": "e2",
                    "to": "e5",
                    "source": "MANUAL_FIX",
                    "token": "",
                },
            }
        )
        err = ws.receive_json()
        assert err["type"] == "move_error"
        assert "message" in err["payload"]

    persisted = client.get(f"/api/matches/{match_id}").json()
    assert persisted["moves"] == []
    assert persisted["fen"] == STARTING_FEN


def test_ws_clock_tap_and_out_of_turn_guard(client_and_match_id):
    client, match_id = client_and_match_id

    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"

        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE", "token": ""}})
        sync = ws.receive_json()
        assert sync["type"] == "clock_sync"
        assert sync["payload"]["clock_running_side"] == "BLACK"
        assert "server_ts" in sync["payload"]

        ws.send_json({"type": "clock_tap", "payload": {"side": "WHITE", "token": ""}})
        err = ws.receive_json()
        assert err["type"] == "move_error"


def test_ws_undo_move_stub(client_and_match_id):
    client, match_id = client_and_match_id

    with client.websocket_connect(f"/ws/match/{match_id}") as ws:
        assert ws.receive_json()["type"] == "match_state"
        ws.send_json({"type": "undo_move", "payload": {"authToken": ""}})
        err = ws.receive_json()
        assert err["type"] == "move_error"
        assert "undo_move" in err["payload"]["message"]
