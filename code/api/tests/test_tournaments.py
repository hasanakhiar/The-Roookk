"""Tournament, staff auth and knockout progression tests.

Runs on in-memory SQLite by default. To run on PostgreSQL (needed for the
row-locking tests), point TEST_DATABASE_URL at an empty database whose name ends
in `_test`; its tables are dropped afterwards.
"""

import os
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import Base, get_db
from app.deps.auth import create_access_token
from app.main import app
from app.models import Match, TournamentParticipant, User, UserRole
from app.services.tournament import advance_winner
from app.ws import match_ws

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
needs_postgres = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="row locks need PostgreSQL (TEST_DATABASE_URL)"
)

FOOLS_MATE = [("f2", "f3"), ("e7", "e5"), ("g2", "g4"), ("d8", "h4")]
SCHOLARS_MATE = [
    ("e2", "e4"),
    ("e7", "e5"),
    ("d1", "h5"),
    ("b8", "c6"),
    ("f1", "c4"),
    ("g8", "f6"),
    ("h5", "f7"),
]


class Env:
    def __init__(self, client: TestClient, session_factory, admin_id: uuid.UUID):
        self.client = client
        self.session = session_factory
        self.admin_id = admin_id
        self.headers = {"Authorization": f"Bearer {create_access_token(admin_id)}"}

    def post(self, path: str, body: dict | None = None, **kwargs):
        kwargs.setdefault("headers", self.headers)
        return self.client.post(f"/api/tournaments{path}", json=body, **kwargs)

    def detail(self, tournament_id: str) -> dict:
        res = self.client.get(f"/api/tournaments/{tournament_id}")
        assert res.status_code == 200
        return res.json()

    def create(self, fmt: str = "ROUND_ROBIN", players: int = 4) -> str:
        res = self.post("", {"name": "Cup", "format": fmt})
        assert res.status_code == 201
        tournament_id = res.json()["id"]
        for i in range(players):
            body = {"display_name": f"Player {i}", "roster_id": f"R{i}"}
            assert self.post(f"/{tournament_id}/participants", body).status_code == 201
        return tournament_id

    def play(self, match_id: str, moves: list[tuple[str, str]]) -> dict:
        with self.client.websocket_connect(f"/ws/match/{match_id}") as ws:
            ws.receive_json()
            for source, target in moves:
                ws.send_json(
                    {"type": "submit_move", "payload": {"from": source, "to": target}}
                )
                message = ws.receive_json()
                assert message["type"] == "move_applied", message
        return message["payload"]


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch):
    if TEST_DATABASE_URL:
        assert make_url(TEST_DATABASE_URL).database.endswith("_test")
        engine = create_engine(TEST_DATABASE_URL)
    else:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)

    with session_factory() as db:
        admin = User(
            username="admin",
            email="admin@test.local",
            password_hash="unused",
            role=UserRole.ADMIN.value,
        )
        db.add(admin)
        db.commit()
        admin_id = admin.id

    def override_get_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(match_ws, "SessionLocal", session_factory)
    try:
        with TestClient(app) as client:
            yield Env(client, session_factory, admin_id)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


# --- Staff auth -----------------------------------------------------------


def _claims_token(**claims) -> str:
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def test_staff_routes_reject_bad_credentials(env: Env):
    tournament_id = env.create(players=0)
    forged = jwt.encode(
        {"sub": str(env.admin_id), "exp": 9999999999}, "x" * 32, algorithm="HS256"
    )
    unsigned = jwt.encode(
        {"sub": str(env.admin_id), "exp": 9999999999}, None, algorithm="none"
    )
    bad_headers = [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {forged}"},
        {"Authorization": f"Bearer {unsigned}"},
        {
            "Authorization": "Bearer "
            + create_access_token(env.admin_id, timedelta(seconds=-5))
        },
        {"Authorization": f"Bearer {_claims_token(sub=str(env.admin_id))}"},
        {"Authorization": f"Bearer {_claims_token(sub='nope', exp=9999999999)}"},
        {"Authorization": f"Bearer {create_access_token(uuid.uuid4())}"},
    ]
    for headers in bad_headers:
        for path, body in [
            ("", {"name": "X", "format": "KNOCKOUT"}),
            (f"/{tournament_id}/participants", {"display_name": "X"}),
            (f"/{tournament_id}/generate-pairings", None),
        ]:
            res = env.post(path, body, headers=headers)
            assert res.status_code == 401, (headers, path)


def test_demoted_user_loses_access_immediately(env: Env):
    with env.session() as db:
        db.get(User, env.admin_id).role = "VIEWER"
        db.commit()
    assert env.post("", {"name": "X", "format": "KNOCKOUT"}).status_code == 401


# --- CRUD and check-in ----------------------------------------------------


def test_public_can_list_and_view_without_login(env: Env):
    tournament_id = env.create(players=1)
    listed = env.client.get("/api/tournaments").json()
    assert [t["id"] for t in listed] == [tournament_id]
    body = env.detail(tournament_id)
    assert body["tournament"]["status"] == "DRAFT"
    assert body["matches"] == []
    assert [p["display_name"] for p in body["participants"]] == ["Player 0"]


def test_public_view_never_exposes_roster_ids(env: Env):
    tournament_id = env.create()
    text = env.client.get(f"/api/tournaments/{tournament_id}").text
    assert "roster_id" not in text
    assert "R0" not in text


def test_unknown_and_malformed_ids(env: Env):
    missing = uuid.uuid4()
    assert env.client.get(f"/api/tournaments/{missing}").status_code == 404
    assert env.client.get("/api/tournaments/nope").status_code == 422
    assert env.post(f"/{missing}/generate-pairings").status_code == 404
    res = env.post(f"/{missing}/participants", {"display_name": "X"})
    assert res.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": "", "format": "KNOCKOUT"},
        {"name": "   ", "format": "KNOCKOUT"},
        {"name": "x" * 129, "format": "KNOCKOUT"},
        {"name": "a\x00b", "format": "KNOCKOUT"},
        {"name": "Cup", "format": "SWISS"},
        {"name": "Cup", "format": "knockout"},
        {"name": 5, "format": "KNOCKOUT"},
        {"name": "Cup", "format": None},
    ],
)
def test_create_rejects_invalid_body(env: Env, body: dict):
    assert env.post("", body).status_code == 422


def test_bangla_name_with_zero_width_joiner_is_accepted(env: Env):
    tournament_id = env.create(players=0)
    name = "র\u200d্যাফি"
    res = env.post(f"/{tournament_id}/participants", {"display_name": name})
    assert res.status_code == 201
    assert res.json()["display_name"] == name


def test_checkin_limits(env: Env):
    tournament_id = env.create(players=3)
    path = f"/{tournament_id}/participants"
    duplicate = env.post(path, {"display_name": "Other", "roster_id": " R0 "})
    assert duplicate.status_code == 409
    assert env.post(path, {"display_name": "Guest"}).status_code == 201
    assert env.post(path, {"display_name": "Fifth"}).status_code == 409


def test_blank_roster_ids_are_not_duplicates(env: Env):
    tournament_id = env.create(players=0)
    for name in ("A", "B"):
        body = {"display_name": name, "roster_id": " "}
        res = env.post(f"/{tournament_id}/participants", body)
        assert res.status_code == 201
        assert res.json()["roster_id"] is None


# --- Pairings -------------------------------------------------------------


def test_round_robin_pairings(env: Env):
    tournament_id = env.create("ROUND_ROBIN")
    res = env.post(f"/{tournament_id}/generate-pairings")
    assert res.status_code == 201
    body = res.json()
    matches = body["matches"]
    players = {p["id"] for p in body["participants"]}

    assert body["tournament"]["status"] == "ACTIVE"
    assert len(matches) == 6
    sides = [(m["white_participant_id"], m["black_participant_id"]) for m in matches]
    assert len({frozenset(pair) for pair in sides}) == 6
    for round_number in (1, 2, 3):
        seated = [
            p
            for m, pair in zip(matches, sides, strict=True)
            if m["round_number"] == round_number
            for p in pair
        ]
        assert sorted(seated) == sorted(players)
    whites = Counter(white for white, _ in sides)
    assert set(whites) == players
    assert set(whites.values()) <= {1, 2}
    assert all(m["status"] == "LIVE" and not m["next_match_id"] for m in matches)


def test_knockout_pairings(env: Env):
    tournament_id = env.create("KNOCKOUT")
    body = env.post(f"/{tournament_id}/generate-pairings").json()
    semi_1, semi_2, final = body["matches"]
    assert [m["round_number"] for m in body["matches"]] == [1, 1, 2]
    assert semi_1["next_match_id"] == semi_2["next_match_id"] == final["id"]
    assert final["status"] == "PENDING"
    assert final["white_name"] is None and final["next_match_id"] is None
    seated = {
        m[key]
        for m in (semi_1, semi_2)
        for key in ("white_participant_id", "black_participant_id")
    }
    assert seated == {p["id"] for p in body["participants"]}


@pytest.mark.parametrize("players", [0, 3])
def test_pairings_need_four_players(env: Env, players: int):
    tournament_id = env.create(players=players)
    assert env.post(f"/{tournament_id}/generate-pairings").status_code == 409


def test_pairings_cannot_be_regenerated_or_joined_late(env: Env):
    tournament_id = env.create()
    assert env.post(f"/{tournament_id}/generate-pairings").status_code == 201
    assert env.post(f"/{tournament_id}/generate-pairings").status_code == 409
    late = env.post(f"/{tournament_id}/participants", {"display_name": "Late"})
    assert late.status_code == 409
    assert len(env.detail(tournament_id)["matches"]) == 6


@needs_postgres
def test_concurrent_generate_creates_one_set(env: Env):
    tournament_id = env.create()
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda _: env.post(f"/{tournament_id}/generate-pairings").status_code,
                range(8),
            )
        )
    assert sorted(codes) == [201] + [409] * 7
    assert len(env.detail(tournament_id)["matches"]) == 6


@needs_postgres
def test_concurrent_checkin_never_exceeds_four(env: Env):
    tournament_id = env.create(players=0)
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda i: env.post(
                    f"/{tournament_id}/participants", {"display_name": f"P{i}"}
                ).status_code,
                range(8),
            )
        )
    assert Counter(codes) == {201: 4, 409: 4}


# --- Standings and progression --------------------------------------------


def _finish(env: Env, match_id: str, result: str) -> None:
    """What POST /api/matches/{id}/result is expected to do to the match row."""
    with env.session() as db:
        match = db.get(Match, uuid.UUID(match_id))
        match.status = "FINISHED"
        match.result = result
        advance_winner(db, match)
        db.commit()


def test_leaderboard_scores_and_shared_ranks(env: Env):
    tournament_id = env.create("ROUND_ROBIN")
    matches = env.post(f"/{tournament_id}/generate-pairings").json()["matches"]
    first, second = matches[:2]
    _finish(env, first["id"], "1-0")
    _finish(env, second["id"], "1/2-1/2")

    board = env.detail(tournament_id)["leaderboard"]
    assert [row["score"] for row in board] == [1.0, 0.5, 0.5, 0.0]
    assert [row["rank"] for row in board] == [1, 2, 2, 4]
    assert board[0]["participant_id"] == first["white_participant_id"]
    assert board[3]["participant_id"] == first["black_participant_id"]
    assert (board[3]["played"], board[3]["losses"]) == (1, 1)


def test_leaderboard_ignores_stored_score_so_nothing_counts_twice(env: Env):
    tournament_id = env.create("ROUND_ROBIN")
    match = env.post(f"/{tournament_id}/generate-pairings").json()["matches"][0]
    _finish(env, match["id"], "1-0")
    with env.session() as db:
        for participant in db.scalars(select(TournamentParticipant)):
            participant.score = 7
        db.commit()
    board = env.detail(tournament_id)["leaderboard"]
    assert sum(row["score"] for row in board) == 1.0


def test_knockout_played_to_the_end_over_websocket(env: Env):
    tournament_id = env.create("KNOCKOUT")
    body = env.post(f"/{tournament_id}/generate-pairings").json()
    semi_1, semi_2, final = body["matches"]

    assert env.play(semi_1["id"], SCHOLARS_MATE)["result"] == "1-0"
    halfway = env.detail(tournament_id)["matches"][2]
    assert halfway["white_participant_id"] == semi_1["white_participant_id"]
    assert halfway["status"] == "PENDING"

    assert env.play(semi_2["id"], FOOLS_MATE)["result"] == "0-1"
    ready = env.detail(tournament_id)["matches"][2]
    assert ready["black_participant_id"] == semi_2["black_participant_id"]
    assert ready["status"] == "LIVE"

    env.play(final["id"], FOOLS_MATE)
    champion = env.detail(tournament_id)["leaderboard"][0]
    assert champion["participant_id"] == semi_2["black_participant_id"]
    assert champion["score"] == 2.0


def test_knockout_draw_does_not_advance_anyone(env: Env):
    tournament_id = env.create("KNOCKOUT")
    matches = env.post(f"/{tournament_id}/generate-pairings").json()["matches"]
    _finish(env, matches[0]["id"], "1/2-1/2")
    final = env.detail(tournament_id)["matches"][2]
    assert final["white_participant_id"] is None
    assert final["black_participant_id"] is None


@needs_postgres
def test_semifinals_finishing_together_both_reach_the_final(env: Env):
    for _ in range(10):
        tournament_id = env.create("KNOCKOUT")
        matches = env.post(f"/{tournament_id}/generate-pairings").json()["matches"]
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda m: _finish(env, m["id"], "1-0"), matches[:2]))
        final = env.detail(tournament_id)["matches"][2]
        assert final["status"] == "LIVE"
        assert final["white_participant_id"] == matches[0]["white_participant_id"]
        assert final["black_participant_id"] == matches[1]["white_participant_id"]
