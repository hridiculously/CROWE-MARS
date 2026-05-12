"""`mars` CLI entry point."""

from __future__ import annotations

import typer

from mars import __version__
from mars.cli import audit as audit_cmd
from mars.cli import refresh as refresh_cmd
from mars.cli import screen as screen_cmd
from mars.cli import serve as serve_cmd
from mars.cli import users as users_cmd
from mars.logging import configure_logging

app = typer.Typer(
    name="mars",
    help="MARS — Multilingual Adverse Risk Scanner. KYC/AML screening for analysts.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

app.add_typer(users_cmd.app, name="users", help="Manage analyst accounts.")
app.add_typer(audit_cmd.app, name="audit", help="Verify and export the audit log.")
app.command("screen", help="Screen a subject against sanctions + adverse media.")(screen_cmd.run)
app.command("refresh-sanctions", help="Re-download the OFAC SDN list.")(refresh_cmd.run)
app.command("serve", help="Start the FastAPI web server (Phase 2+).")(serve_cmd.run)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"mars {__version__}")
        raise typer.Exit()


@app.callback()
def _global_options(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
    ),
    log_level: str = typer.Option(
        "INFO", "--log-level", envvar="MARS_LOG_LEVEL", help="Log level (DEBUG/INFO/WARN/ERROR)."
    ),
    json_logs: bool = typer.Option(
        False, "--json-logs", envvar="MARS_LOG_JSON", help="Emit JSON-lines logs."
    ),
) -> None:
    configure_logging(level=log_level, json=json_logs)


if __name__ == "__main__":  # pragma: no cover
    app()
