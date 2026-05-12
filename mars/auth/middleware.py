"""FastAPI session integration.

Uses Starlette's signed-cookie SessionMiddleware. The session payload is just
`{"user_id": <int>}`; we look the user up on each request.

Two helpers are exported:
  - `install_session_middleware(app)`: call from the FastAPI factory.
  - `require_user`: FastAPI dependency yielding the current `User` or raising 401.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session
from starlette.middleware.sessions import SessionMiddleware

from mars.auth.models import User
from mars.auth.service import get_user
from mars.config import get_settings
from mars.db import get_engine
from mars.logging import get_logger

log = get_logger(__name__)

_MIN_SECRET_LEN = 32


def _resolve_session_secret() -> str:
    env_var = get_settings().ui.session_secret_env
    secret = os.getenv(env_var, "")
    if len(secret) < _MIN_SECRET_LEN:
        raise RuntimeError(
            f"{env_var} must be set to a random string of at least {_MIN_SECRET_LEN} characters "
            "before MARS can serve HTTP requests. See docs/deployment.md."
        )
    return secret


def install_session_middleware(app) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    app.add_middleware(
        SessionMiddleware,
        secret_key=_resolve_session_secret(),
        session_cookie="mars_session",
        max_age=settings.ui.session_idle_timeout_minutes * 60,
        same_site="lax",
        https_only=False,  # set to True behind TLS; document in deployment guide
    )


def _get_db_session() -> Iterator[Session]:  # pragma: no cover  — pure plumbing
    with Session(get_engine()) as s:
        yield s


def require_user(
    request: Request,
    db: Session = Depends(_get_db_session),
) -> User:
    """FastAPI dependency: return the signed-in user or raise 401."""
    user_id = request.session.get("user_id")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    user = db.get(User, user_id)
    if user is None or user.disabled_at is not None:
        request.session.clear()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session invalid")
    return user


def sign_in(request: Request, user: User) -> None:
    request.session["user_id"] = user.id
    log.info("session.sign_in", user_id=user.id, username=user.username)


def sign_out(request: Request) -> None:
    user_id = request.session.get("user_id")
    request.session.clear()
    log.info("session.sign_out", user_id=user_id)


def get_user_by_username(db: Session, username: str) -> User | None:
    return get_user(db, username)
