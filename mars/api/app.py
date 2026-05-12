"""FastAPI app factory.

Phase 1 ships:
  - `/health` — liveness + version + LLM-backend mode
  - `/login` GET (form) and POST (authenticate)
  - `/logout` POST
  - `/` index — placeholder; the full analyst UI lights up in Phase 2

Wiring:
  - Session middleware installed at startup (requires `MARS_SESSION_SECRET` env var).
  - All non-public routes depend on `require_user`.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from mars import __version__
from mars.auth import service as auth_service
from mars.auth.middleware import (
    install_session_middleware,
    require_user,
    sign_in,
    sign_out,
)
from mars.config import get_settings
from mars.db import get_engine
from mars.logging import configure_logging, get_logger

log = get_logger(__name__)


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="MARS", version=__version__, docs_url=None, redoc_url=None)
    install_session_middleware(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        settings = get_settings()
        return {
            "status": "ok",
            "mars_version": __version__,
            "llm_backend": settings.llm.backend,
        }

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request) -> HTMLResponse:
        if request.session.get("user_id"):
            return HTMLResponse(
                '<script>window.location="/"</script>', status_code=status.HTTP_302_FOUND
            )
        return HTMLResponse(_login_page())

    @app.post("/login")
    def login_submit(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
    ) -> RedirectResponse:
        with Session(get_engine()) as s:
            try:
                user = auth_service.authenticate(s, username=username, password=password)
                s.commit()
            except (
                auth_service.UserNotFoundError,
                auth_service.InvalidPasswordError,
            ) as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials"
                ) from exc
        sign_in(request, user)
        return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)

    @app.post("/logout")
    def logout(request: Request) -> RedirectResponse:
        sign_out(request)
        return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)

    @app.get("/", response_class=HTMLResponse)
    def index(user=Depends(require_user)) -> HTMLResponse:  # type: ignore[no-untyped-def]
        return HTMLResponse(
            f"""<!doctype html><html><body style="font-family:sans-serif;padding:24px">
<h1>MARS</h1>
<p>Signed in as <strong>{user.username}</strong>.</p>
<p>The analyst UI ships in Phase 2. For now use the CLI:</p>
<pre>mars screen --name &quot;...&quot; --as {user.username}</pre>
<form method="post" action="/logout"><button>Log out</button></form>
<hr><small>MARS assists analysts; it does not make compliance decisions.</small>
</body></html>"""
        )

    return app


def _login_page() -> str:
    return """<!doctype html><html><body style="font-family:sans-serif;padding:24px;max-width:24em;margin:auto">
<h1>MARS sign in</h1>
<form method="post" action="/login">
  <p><label>Username<br><input name="username" autofocus required></label></p>
  <p><label>Password<br><input name="password" type="password" required></label></p>
  <button>Sign in</button>
</form>
<hr><small>MARS assists analysts; it does not make compliance decisions.</small>
</body></html>"""
