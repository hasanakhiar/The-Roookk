import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class UserRole(str, Enum):
    ADMIN = "ADMIN"
    MANAGER = "MANAGER"


class TournamentFormat(str, Enum):
    KNOCKOUT = "KNOCKOUT"
    ROUND_ROBIN = "ROUND_ROBIN"


class TournamentStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"


class MatchStatus(str, Enum):
    PENDING = "PENDING"
    LIVE = "LIVE"
    FINISHED = "FINISHED"


class ClockSide(str, Enum):
    WHITE = "WHITE"
    BLACK = "BLACK"


class MoveSource(str, Enum):
    CV = "CV"
    MANUAL_FIX = "MANUAL_FIX"


class DeviceRole(str, Enum):
    CAPTURE = "CAPTURE"
    CLOCK = "CLOCK"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default=UserRole.MANAGER.value)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    tournaments: Mapped[list["Tournament"]] = relationship(back_populates="creator")


class Tournament(Base):
    __tablename__ = "tournaments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    format: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=TournamentStatus.DRAFT.value
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    creator: Mapped["User"] = relationship(back_populates="tournaments")
    participants: Mapped[list["TournamentParticipant"]] = relationship(
        back_populates="tournament", cascade="all, delete-orphan"
    )
    matches: Mapped[list["Match"]] = relationship(
        back_populates="tournament", cascade="all, delete-orphan"
    )


class TournamentParticipant(Base):
    __tablename__ = "tournament_participants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tournament_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    roster_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    tournament: Mapped["Tournament"] = relationship(back_populates="participants")


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tournament_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    white_participant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tournament_participants.id", ondelete="SET NULL"), nullable=True
    )
    black_participant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tournament_participants.id", ondelete="SET NULL"), nullable=True
    )
    next_match_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("matches.id", ondelete="SET NULL"), nullable=True
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    board_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=MatchStatus.PENDING.value
    )
    result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    current_fen: Mapped[str] = mapped_column(Text, nullable=False, default=STARTING_FEN)
    pgn: Mapped[str] = mapped_column(Text, nullable=False, default="")
    white_clock_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=600000)
    black_clock_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=600000)
    clock_running_side: Mapped[str | None] = mapped_column(String(16), nullable=True)
    clock_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    tournament: Mapped["Tournament"] = relationship(back_populates="matches")
    white_participant: Mapped["TournamentParticipant | None"] = relationship(
        foreign_keys=[white_participant_id]
    )
    black_participant: Mapped["TournamentParticipant | None"] = relationship(
        foreign_keys=[black_participant_id]
    )
    moves: Mapped[list["MoveEvent"]] = relationship(
        back_populates="match", cascade="all, delete-orphan", order_by="MoveEvent.ply"
    )
    device_tokens: Mapped[list["BoardDeviceToken"]] = relationship(
        back_populates="match", cascade="all, delete-orphan"
    )


class MoveEvent(Base):
    __tablename__ = "move_events"
    __table_args__ = (UniqueConstraint("match_id", "ply", name="uq_move_events_match_ply"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    match_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply: Mapped[int] = mapped_column(Integer, nullable=False)
    san: Mapped[str] = mapped_column(String(32), nullable=False)
    uci: Mapped[str] = mapped_column(String(10), nullable=False)
    fen_after: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    white_clock_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    black_clock_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    match: Mapped["Match"] = relationship(back_populates="moves")


class BoardDeviceToken(Base):
    __tablename__ = "board_device_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    match_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_role: Mapped[str] = mapped_column(String(16), nullable=False)
    pairing_pin: Mapped[str] = mapped_column(String(6), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    calibration_corners_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    match: Mapped["Match"] = relationship(back_populates="device_tokens")
