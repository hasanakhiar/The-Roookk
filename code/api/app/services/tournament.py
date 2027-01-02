import random
from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Match,
    MatchStatus,
    Tournament,
    TournamentFormat,
    TournamentParticipant,
)
from app.schemas.tournament import LeaderboardEntry

PLAYERS_PER_TOURNAMENT = 4

# Berger table for 4 players: (white, black) draw numbers per round. Everyone
# meets once and nobody gets more than two games with the same colour.
ROUND_ROBIN_4 = (
    ((0, 3), (1, 2)),
    ((3, 2), (0, 1)),
    ((1, 3), (2, 0)),
)

# result -> (white points, black points)
POINTS = {"1-0": (1.0, 0.0), "0-1": (0.0, 1.0), "1/2-1/2": (0.5, 0.5)}


def build_matches(
    tournament: Tournament, players: Sequence[TournamentParticipant]
) -> list[Match]:
    """Pair exactly four players, drawing lots for their positions."""
    drawn = random.sample(list(players), PLAYERS_PER_TOURNAMENT)

    def pair(round_number: int, board: int, white: int, black: int) -> Match:
        # LIVE means "open for play": the WebSocket refuses moves and clock taps
        # otherwise. No clock runs until the first tap.
        return Match(
            tournament_id=tournament.id,
            white_participant_id=drawn[white].id,
            black_participant_id=drawn[black].id,
            round_number=round_number,
            board_number=board,
            status=MatchStatus.LIVE.value,
        )

    if tournament.format == TournamentFormat.ROUND_ROBIN.value:
        return [
            pair(round_number, board, white, black)
            for round_number, boards in enumerate(ROUND_ROBIN_4, start=1)
            for board, (white, black) in enumerate(boards, start=1)
        ]

    final = Match(tournament_id=tournament.id, round_number=2, board_number=1)
    return [final, pair(1, 1, 0, 3), pair(1, 2, 1, 2)]


def advance_winner(db: Session, match: Match) -> None:
    """Seat a finished knockout match's winner in the next match.

    Call after setting `match.result`, before committing. Draws are left for
    staff to settle, since a knockout needs a winner.
    """
    white_points, black_points = POINTS.get(match.result or "", (0.0, 0.0))
    if match.next_match_id is None or white_points == black_points:
        return
    winner_id = (
        match.white_participant_id
        if white_points > black_points
        else match.black_participant_id
    )

    # Lock the row: both semi-finals may finish at the same moment.
    next_match = db.scalar(
        select(Match)
        .where(Match.id == match.next_match_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if next_match is None or next_match.status != MatchStatus.PENDING.value:
        return

    if match.board_number % 2 == 1:
        next_match.white_participant_id = winner_id
    else:
        next_match.black_participant_id = winner_id
    if next_match.white_participant_id and next_match.black_participant_id:
        next_match.status = MatchStatus.LIVE.value


def build_leaderboard(
    participants: Iterable[TournamentParticipant], matches: Iterable[Match]
) -> list[LeaderboardEntry]:
    """Standings computed from finished matches.

    Results are the single source of truth here, so a game ended by checkmate
    and one confirmed by staff both count, and neither can count twice.
    """
    rows = {
        p.id: LeaderboardEntry(
            rank=0,
            participant_id=p.id,
            display_name=p.display_name,
            played=0,
            wins=0,
            draws=0,
            losses=0,
            score=0.0,
        )
        for p in participants
    }

    for match in matches:
        if match.status != MatchStatus.FINISHED.value or match.result not in POINTS:
            continue
        sides = (match.white_participant_id, match.black_participant_id)
        for participant_id, points in zip(sides, POINTS[match.result], strict=True):
            row = rows.get(participant_id)
            if row is None:
                continue
            row.played += 1
            row.score += points
            row.wins += points == 1.0
            row.draws += points == 0.5
            row.losses += points == 0.0

    ordered = sorted(rows.values(), key=lambda r: (-r.score, r.display_name.casefold()))
    for index, row in enumerate(ordered):
        tied = index > 0 and ordered[index - 1].score == row.score
        row.rank = ordered[index - 1].rank if tied else index + 1
    return ordered
