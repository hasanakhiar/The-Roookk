from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Match
from app.schemas.match import MatchStateOut, MoveEventOut
from app.services.chess_engine import compute_live_clocks

router = APIRouter(prefix="/api/matches", tags=["matches"])


def serialize_match(match: Match, now: datetime | None = None) -> MatchStateOut:
    w_ms, b_ms = compute_live_clocks(
        white_clock_ms=match.white_clock_ms,
        black_clock_ms=match.black_clock_ms,
        clock_running_side=match.clock_running_side,
        clock_updated_at=match.clock_updated_at,
        now=now,
    )
    return MatchStateOut(
        id=match.id,
        status=match.status,
        result=match.result,
        fen=match.current_fen,
        pgn=match.pgn,
        moves=[MoveEventOut.model_validate(m) for m in match.moves],
        white_clock_ms=w_ms,
        black_clock_ms=b_ms,
        clock_running_side=match.clock_running_side,
        white_name=(
            match.white_participant.display_name if match.white_participant else None
        ),
        black_name=(
            match.black_participant.display_name if match.black_participant else None
        ),
    )


@router.get("/{match_id}", response_model=MatchStateOut)
def get_match(match_id: UUID, db: Session = Depends(get_db)) -> MatchStateOut:
    stmt = (
        select(Match)
        .where(Match.id == match_id)
        .options(
            selectinload(Match.white_participant),
            selectinload(Match.black_participant),
            selectinload(Match.moves),
        )
    )
    match = db.scalar(stmt)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    return serialize_match(match)
