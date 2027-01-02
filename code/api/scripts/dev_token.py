"""Print a 12-hour staff token for the seeded admin (local development only).

Lets staff-only routes be used until POST /api/auth/login is merged.
"""

from sqlalchemy import select

from app.db import SessionLocal
from app.deps.auth import create_access_token
from app.models import User
from scripts.seed import ADMIN_EMAIL


def main() -> None:
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == ADMIN_EMAIL))
        if admin is None:
            raise SystemExit("No seeded admin. Run: uv run python -m scripts.seed")
        print(create_access_token(admin.id))


if __name__ == "__main__":
    main()
