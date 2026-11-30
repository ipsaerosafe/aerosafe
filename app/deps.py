"""FastAPI dependencies: current user and role checks."""

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ROLE_SUPERVISOR, User
from app.security import decode_access_token

# Reads the bearer token from the Authorization header; tokenUrl only
# tells the OpenAPI docs where to log in.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """Return the user authenticated by the request's bearer token.

    Args:
        token: JWT access token taken from the Authorization header.
        db: database session for the request.

    Returns:
        The User whose username is the token subject.

    Raises:
        HTTPException: 401 if the token is invalid, expired, or names a
            user that no longer exists.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentification invalide ou expirée",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError as exc:
        raise unauthorized from exc
    user = db.scalar(select(User).where(User.username == payload.get("sub")))
    if user is None:
        raise unauthorized
    return user


def require_supervisor(user: User = Depends(get_current_user)) -> User:
    """Ensure the authenticated user has the supervisor role.

    Args:
        user: the authenticated user.

    Returns:
        The same user, when they are a supervisor.

    Raises:
        HTTPException: 403 if the user is not a supervisor.
    """
    if user.role != ROLE_SUPERVISOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Action réservée au profil Superviseur",
        )
    return user
