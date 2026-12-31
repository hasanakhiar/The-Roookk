from sqlalchemy import select

from app.db import SessionLocal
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
from app.security import hash_password

ADMIN_EMAIL = "admin@theroook.local"
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"
DEMO_TOURNAMENT_NAME = "IUT Demo Cup"


def seed() -> None:
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == ADMIN_EMAIL))
        if admin is None:
            admin = User(
                username=ADMIN_USERNAME,
                email=ADMIN_EMAIL,
                password_hash=hash_password(ADMIN_PASSWORD),
                role=UserRole.ADMIN.value,
            )
            db.add(admin)
            db.flush()

        tournament = db.scalar(
            select(Tournament).where(Tournament.name == DEMO_TOURNAMENT_NAME)
        )
        if tournament is None:
            tournament = Tournament(
                name=DEMO_TOURNAMENT_NAME,
                format=TournamentFormat.ROUND_ROBIN.value,
                status=TournamentStatus.ACTIVE.value,
                created_by=admin.id,
            )
            db.add(tournament)
            db.flush()

        def get_or_create_participant(
            display_name: str, roster_id: str
        ) -> TournamentParticipant:
            participant = db.scalar(
                select(TournamentParticipant).where(
                    TournamentParticipant.tournament_id == tournament.id,
                    TournamentParticipant.roster_id == roster_id,
                )
            )
            if participant is None:
                participant = TournamentParticipant(
                    tournament_id=tournament.id,
                    display_name=display_name,
                    roster_id=roster_id,
                )
                db.add(participant)
                db.flush()
            return participant

        white = get_or_create_participant("Emon (White)", "230042104")
        black = get_or_create_participant("Akhiar (Black)", "230042118")

        match = db.scalar(
            select(Match).where(
                Match.tournament_id == tournament.id,
                Match.round_number == 1,
                Match.board_number == 1,
            )
        )
        if match is None:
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
            db.flush()

        db.commit()

        print("=== The Roook Seed Complete ===")
        print(f"Admin Login:    {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
        print(f"Tournament ID:  {tournament.id} ({tournament.name})")
        print(f"Sample Match:   {match.id} ({white.display_name} vs {black.display_name})")


if __name__ == "__main__":
    seed()
