"""initial_schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-31 11:18:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "tournaments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("format", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_tournaments_created_by"), "tournaments", ["created_by"], unique=False
    )

    op.create_table(
        "tournament_participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tournament_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("roster_id", sa.String(length=64), nullable=True),
        sa.Column("score", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tournament_id"], ["tournaments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_tournament_participants_tournament_id"),
        "tournament_participants",
        ["tournament_id"],
        unique=False,
    )

    op.create_table(
        "matches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tournament_id", sa.Uuid(), nullable=False),
        sa.Column("white_participant_id", sa.Uuid(), nullable=True),
        sa.Column("black_participant_id", sa.Uuid(), nullable=True),
        sa.Column("next_match_id", sa.Uuid(), nullable=True),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("board_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("current_fen", sa.Text(), nullable=False, server_default=STARTING_FEN),
        sa.Column("pgn", sa.Text(), nullable=False, server_default=""),
        sa.Column("white_clock_ms", sa.Integer(), nullable=False, server_default="600000"),
        sa.Column("black_clock_ms", sa.Integer(), nullable=False, server_default="600000"),
        sa.Column("clock_running_side", sa.String(length=16), nullable=True),
        sa.Column("clock_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["black_participant_id"], ["tournament_participants.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["next_match_id"], ["matches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["tournament_id"], ["tournaments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["white_participant_id"], ["tournament_participants.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_matches_tournament_id"), "matches", ["tournament_id"], unique=False
    )

    op.create_table(
        "move_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("ply", sa.Integer(), nullable=False),
        sa.Column("san", sa.String(length=32), nullable=False),
        sa.Column("uci", sa.String(length=10), nullable=False),
        sa.Column("fen_after", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("white_clock_ms", sa.Integer(), nullable=False),
        sa.Column("black_clock_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("match_id", "ply", name="uq_move_events_match_ply"),
    )
    op.create_index(
        op.f("ix_move_events_match_id"), "move_events", ["match_id"], unique=False
    )

    op.create_table(
        "board_device_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("device_role", sa.String(length=16), nullable=False),
        sa.Column("pairing_pin", sa.String(length=6), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "calibration_corners_json",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_board_device_tokens_match_id"),
        "board_device_tokens",
        ["match_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_board_device_tokens_pairing_pin"),
        "board_device_tokens",
        ["pairing_pin"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_board_device_tokens_pairing_pin"), table_name="board_device_tokens")
    op.drop_index(op.f("ix_board_device_tokens_match_id"), table_name="board_device_tokens")
    op.drop_table("board_device_tokens")
    op.drop_index(op.f("ix_move_events_match_id"), table_name="move_events")
    op.drop_table("move_events")
    op.drop_index(op.f("ix_matches_tournament_id"), table_name="matches")
    op.drop_table("matches")
    op.drop_index(
        op.f("ix_tournament_participants_tournament_id"),
        table_name="tournament_participants",
    )
    op.drop_table("tournament_participants")
    op.drop_index(op.f("ix_tournaments_created_by"), table_name="tournaments")
    op.drop_table("tournaments")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")
