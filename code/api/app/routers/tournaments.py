from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.deps.auth import get_current_staff
from app.models import (
    Match,
    Tournament,
    TournamentParticipant,
    TournamentStatus,
    User,
)
from app.schemas.tournament import (
    ParticipantCreate,
    ParticipantOut,
    ParticipantStaffOut,
    TournamentCreate,
    TournamentDetailOut,
    TournamentMatchOut,
    TournamentOut,
)
from app.services.tournament import (
    PLAYERS_PER_TOURNAMENT,
    build_leaderboard,
    build_matches,
)

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])


def _load_detail(db: Session, tournament_id: UUID) -> TournamentDetailOut:
    tournament = db.scalar(
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(
            selectinload(Tournament.participants),
            selectinload(Tournament.matches).selectinload(Match.white_participant),
            selectinload(Tournament.matches).selectinload(Match.black_participant),
        )
    )
    if tournament is None:
        raise HTTPException(status_code=404, detail="Tournament not found")

    matches = sorted(
        tournament.matches, key=lambda m: (m.round_number, m.board_number)
    )
    participants = sorted(
        tournament.participants, key=lambda p: p.display_name.casefold()
    )
    return TournamentDetailOut(
        tournament=TournamentOut.model_validate(tournament),
        participants=[ParticipantOut.model_validate(p) for p in participants],
        matches=[
            TournamentMatchOut(
                id=m.id,
                round_number=m.round_number,
                board_number=m.board_number,
                status=m.status,
                result=m.result,
                white_participant_id=m.white_participant_id,
                black_participant_id=m.black_participant_id,
                white_name=m.white_participant.display_name if m.white_participant else None,
                black_name=m.black_participant.display_name if m.black_participant else None,
                next_match_id=m.next_match_id,
            )
            for m in matches
        ],
        leaderboard=build_leaderboard(participants, matches),
    )


def _lock_unpaired(db: Session, tournament_id: UUID) -> Tournament:
    """Lock the tournament row so concurrent sign-ups and pairings queue up."""
    tournament = db.scalar(
        select(Tournament).where(Tournament.id == tournament_id).with_for_update()
    )
    if tournament is None:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if db.scalar(select(Match.id).where(Match.tournament_id == tournament_id).limit(1)):
        raise HTTPException(status_code=409, detail="Pairings are already generated")
    return tournament


@router.get("", response_model=list[TournamentOut])
def list_tournaments(db: Session = Depends(get_db)) -> list[Tournament]:
    stmt = select(Tournament).order_by(Tournament.created_at.desc(), Tournament.name)
    return list(db.scalars(stmt))


@router.post("", response_model=TournamentOut, status_code=status.HTTP_201_CREATED)
def create_tournament(
    body: TournamentCreate,
    db: Session = Depends(get_db),
    staff: User = Depends(get_current_staff),
) -> Tournament:
    tournament = Tournament(
        name=body.name, format=body.format.value, created_by=staff.id
    )
    db.add(tournament)
    db.commit()
    return tournament


@router.get("/{tournament_id}", response_model=TournamentDetailOut)
def get_tournament(
    tournament_id: UUID, db: Session = Depends(get_db)
) -> TournamentDetailOut:
    return _load_detail(db, tournament_id)


@router.post(
    "/{tournament_id}/participants",
    response_model=ParticipantStaffOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_staff)],
)
def add_participant(
    tournament_id: UUID, body: ParticipantCreate, db: Session = Depends(get_db)
) -> TournamentParticipant:
    _lock_unpaired(db, tournament_id)

    in_tournament = TournamentParticipant.tournament_id == tournament_id
    count = db.scalar(
        select(func.count()).select_from(TournamentParticipant).where(in_tournament)
    )
    if count >= PLAYERS_PER_TOURNAMENT:
        raise HTTPException(
            status_code=409,
            detail=f"Tournament is full ({PLAYERS_PER_TOURNAMENT} players)",
        )

    roster_id = body.roster_id or None
    if roster_id and db.scalar(
        select(TournamentParticipant.id).where(
            in_tournament, TournamentParticipant.roster_id == roster_id
        )
    ):
        raise HTTPException(
            status_code=409, detail="A player with this roster ID is already registered"
        )

    participant = TournamentParticipant(
        tournament_id=tournament_id,
        display_name=body.display_name,
        roster_id=roster_id,
    )
    db.add(participant)
    db.commit()
    return participant


@router.post(
    "/{tournament_id}/generate-pairings",
    response_model=TournamentDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_staff)],
)
def generate_pairings(
    tournament_id: UUID, db: Session = Depends(get_db)
) -> TournamentDetailOut:
    tournament = _lock_unpaired(db, tournament_id)
    players = tournament.participants
    if len(players) != PLAYERS_PER_TOURNAMENT:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Pairings need exactly {PLAYERS_PER_TOURNAMENT} players, "
                f"this tournament has {len(players)}"
            ),
        )

    matches = build_matches(tournament, players)
    db.add_all(matches)
    db.flush()
    final = next((m for m in matches if m.white_participant_id is None), None)
    if final is not None:
        for match in matches:
            if match is not final:
                match.next_match_id = final.id
    tournament.status = TournamentStatus.ACTIVE.value
    db.commit()
    db.expire_all()
    return _load_detail(db, tournament_id)
