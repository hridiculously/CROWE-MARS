"""`mars serve` — start the FastAPI web server.

Phase 1 ships a minimal app with login + health; the full analyst UI lights up in Phase 2.
"""

from __future__ import annotations

import typer
import uvicorn


def run(
    host: str = typer.Option("0.0.0.0", "--host"),  # noqa: S104 — intentional for container deploy
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on code changes (dev only)."),
) -> None:
    uvicorn.run(
        "mars.api.app:create_app",
        host=host,
        port=port,
        reload=reload,
        factory=True,
    )
