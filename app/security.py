"""Password hashing (PBKDF2-SHA256) and JWT handling."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.config import get_settings

ALGORITHM = "HS256"
_PREFIX = "pbkdf2_sha256"


def hash_password(password: str, iterations: int | None = None) -> str:
    """Hash a password with PBKDF2-SHA256 and a random 16-byte salt.

    The iteration count is stored in the hash, so it can be raised later
    without invalidating existing passwords.

    Args:
        password: plain-text password.
        iterations: PBKDF2 iteration count; defaults to the
            `password_hash_iterations` setting.

    Returns:
        A string `pbkdf2_sha256$<iterations>$<salt>$<digest>` with the salt
        and digest base64-encoded.
    """
    iterations = iterations or get_settings().password_hash_iterations
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "$".join(
        [
            _PREFIX,
            str(iterations),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    """Check a password against a hash made by `hash_password`.

    The digests are compared in constant time to avoid timing attacks.

    Args:
        password: plain-text password to check.
        stored: stored hash string.

    Returns:
        True if the password matches; False otherwise, including when the
        stored hash is malformed or uses another scheme.
    """
    try:
        prefix, iterations, salt_b64, digest_b64 = stored.split("$")
    except ValueError:
        return False
    if prefix != _PREFIX:
        return False
    salt = base64.b64decode(salt_b64)
    expected = base64.b64decode(digest_b64)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt, int(iterations)
    )
    return hmac.compare_digest(digest, expected)


def create_access_token(username: str, role: str) -> str:
    """Create a signed JWT access token for a user.

    Args:
        username: user login, stored as the `sub` claim.
        role: user role, stored as the `role` claim.

    Returns:
        The encoded token, valid for `access_token_expire_minutes`.
    """
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT access token.

    Args:
        token: encoded JWT.

    Returns:
        The token claims (`sub`, `role`, `iat`, `exp`).

    Raises:
        jwt.PyJWTError: if the token is invalid or expired.
    """
    return jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
