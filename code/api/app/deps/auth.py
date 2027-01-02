from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User, UserRole

ALGORITHM = "HS256"
STAFF_ROLES = {UserRole.ADMIN.value, UserRole.MANAGER.value}

_bearer = HTTPBearer(auto_error=False)


def create_access_token(user_id: UUID, expires_in: timedelta = timedelta(hours=12)) -> str:
    claims = {"sub": str(user_id), "exp": datetime.now(timezone.utc) + expires_in}
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def get_current_staff(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Return the logged-in ADMIN/MANAGER, or raise 401."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Staff login required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        user_id = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise unauthorized from exc

    # Role is read from the database, not the token, so a demotion applies at once.
    user = db.get(User, user_id)
    if user is None or user.role not in STAFF_ROLES:
        raise unauthorized
    return user
