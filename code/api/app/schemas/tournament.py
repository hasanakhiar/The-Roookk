import unicodedata
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.models import TournamentFormat


def _no_control_chars(value: str) -> str:
    # PostgreSQL text columns reject NUL. Only category Cc is refused: str.isprintable()
    # would also refuse the zero-width joiners used in Bangla names.
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError("must not contain control characters")
    return value


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
    AfterValidator(_no_control_chars),
]
RosterId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=64),
    AfterValidator(_no_control_chars),
]


class TournamentCreate(BaseModel):
    name: Name
    format: TournamentFormat


class ParticipantCreate(BaseModel):
    display_name: Name
    roster_id: RosterId | None = None


class TournamentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    format: str
    status: str
    created_at: datetime


class ParticipantOut(BaseModel):
    """Public view: leaves out roster_id because it holds a student ID."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str


class ParticipantStaffOut(ParticipantOut):
    roster_id: str | None


class TournamentMatchOut(BaseModel):
    id: UUID
    round_number: int
    board_number: int
    status: str
    result: str | None
    white_participant_id: UUID | None
    black_participant_id: UUID | None
    white_name: str | None
    black_name: str | None
    next_match_id: UUID | None


class LeaderboardEntry(BaseModel):
    rank: int
    participant_id: UUID
    display_name: str
    played: int
    wins: int
    draws: int
    losses: int
    score: float


class TournamentDetailOut(BaseModel):
    tournament: TournamentOut
    participants: list[ParticipantOut]
    matches: list[TournamentMatchOut]
    leaderboard: list[LeaderboardEntry]
