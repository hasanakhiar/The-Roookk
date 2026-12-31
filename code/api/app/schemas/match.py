from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import MoveSource


class MoveEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ply: int
    san: str
    uci: str
    fen_after: str
    source: str
    white_clock_ms: int
    black_clock_ms: int
    created_at: datetime


class MatchStateOut(BaseModel):
    id: UUID
    status: str
    result: str | None
    fen: str
    pgn: str
    moves: list[MoveEventOut]
    white_clock_ms: int
    black_clock_ms: int
    clock_running_side: str | None
    white_name: str | None
    black_name: str | None


class SubmitMovePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_square: str = Field(alias="from")
    to: str
    promotion: str | None = None
    source: MoveSource = MoveSource.MANUAL_FIX
    token: str = ""
