from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.config import get_settings

settings = get_settings()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user_id: int, role: str, portal: str, session_id: str) -> str:
    """`sid` ties the token to a revocable server-side session (task P0-14)."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "portal": portal,
        "sid": session_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_mfa_challenge_token(user_id: int, portal: str) -> str:
    """Short-lived proof that the password step passed, carried between the two halves
    of an MFA login (task P0-28). It authorises nothing on its own."""
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "portal": portal, "use": "mfa", "iat": now, "exp": now + timedelta(minutes=5)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
