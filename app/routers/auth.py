"""Authentication endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import ROLE_USER, User
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    """Credentials submitted to create an account."""

    username: str = Field(
        min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    password: str = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    """Public view of a user account."""

    id: int
    username: str
    role: str

    model_config = {"from_attributes": True}


@router.post("/login")
def login(
    form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Exchange a username and password for a JWT access token.

    Args:
        form: OAuth2 password form with the username and password.
        db: database session.

    Returns:
        The bearer access token with the user's name and role.

    Raises:
        HTTPException: 401 if the credentials are wrong.
    """
    user = db.scalar(select(User).where(User.username == form.username))
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Identifiant ou mot de passe incorrect",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "access_token": create_access_token(user.username, user.role),
        "token_type": "bearer",
        "role": user.role,
        "username": user.username,
    }


@router.post(
    "/register", response_model=UserOut, status_code=status.HTTP_201_CREATED
)
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> User:
    """Create an account; public registration always creates an Utilisateur.

    A `role` sent in the payload is ignored on purpose.

    Args:
        payload: the requested username and password.
        db: database session.

    Returns:
        The created user, serialised by `UserOut`.

    Raises:
        HTTPException: 409 if the username is already taken.
    """
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ce nom d'utilisateur existe déjà"
        )
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=ROLE_USER,
    )
    db.add(user)
    db.commit()
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    """Return the authenticated user.

    Args:
        user: authenticated user.

    Returns:
        The current user, serialised by `UserOut`.
    """
    return user
