"""User CRUD + password hashing (argon2id)."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlmodel import Session, select

from mars.auth.models import User
from mars.logging import get_logger

log = get_logger(__name__)

# argon2id defaults from argon2-cffi are OWASP-recommended (m=64MB, t=3, p=4 currently).
# Pinned explicitly so the parameters don't drift silently with library upgrades.
_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)


class AuthError(Exception):
    """Base for authentication errors."""


class UserExistsError(AuthError):
    pass


class UserNotFoundError(AuthError):
    pass


class InvalidPasswordError(AuthError):
    pass


def hash_password(plain: str) -> str:
    return _HASHER.hash(plain)


def verify_password(stored_hash: str, plain: str) -> bool:
    try:
        _HASHER.verify(stored_hash, plain)
    except VerifyMismatchError:
        return False
    return True


def needs_rehash(stored_hash: str) -> bool:
    return _HASHER.check_needs_rehash(stored_hash)


def create_user(
    session: Session, *, username: str, password: str, display_name: str | None = None
) -> User:
    if session.exec(select(User).where(User.username == username)).first() is not None:
        raise UserExistsError(username)
    user = User(
        username=username,
        password_hash=hash_password(password),
        display_name=display_name or username,
    )
    session.add(user)
    session.flush()
    log.info("user.created", username=username, user_id=user.id)
    return user


def get_user(session: Session, username: str) -> User | None:
    return session.exec(select(User).where(User.username == username)).first()


def authenticate(session: Session, *, username: str, password: str) -> User:
    user = get_user(session, username)
    if user is None or user.disabled_at is not None:
        raise UserNotFoundError(username)
    if not verify_password(user.password_hash, password):
        raise InvalidPasswordError(username)
    # Opportunistic rehash if the cost parameters changed.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        session.add(user)
    return user


def set_password(session: Session, *, username: str, new_password: str) -> User:
    user = get_user(session, username)
    if user is None:
        raise UserNotFoundError(username)
    user.password_hash = hash_password(new_password)
    session.add(user)
    log.info("user.password_changed", username=username)
    return user


def list_users(session: Session) -> list[User]:
    from sqlalchemy import asc as sa_asc

    return list(session.exec(select(User).order_by(sa_asc(User.id))).all())  # type: ignore[arg-type]
