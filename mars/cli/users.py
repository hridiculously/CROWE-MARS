"""`mars users` subcommands."""

from __future__ import annotations

import getpass
import sys

import typer
from rich.console import Console
from rich.table import Table
from sqlmodel import Session

from mars.auth import service as auth_service
from mars.db import get_engine

app = typer.Typer(help="Manage analyst accounts.")
console = Console()


def _read_password(prompt: str, *, confirm: bool, supplied: str | None) -> str:
    if supplied:
        return supplied
    if not sys.stdin.isatty():
        typer.echo("Refusing to read password from non-TTY without --password.", err=True)
        raise typer.Exit(2)
    pw = getpass.getpass(prompt)
    if confirm and pw != getpass.getpass("Confirm password: "):
        typer.echo("Passwords do not match.", err=True)
        raise typer.Exit(2)
    if len(pw) < 8:
        typer.echo("Password must be at least 8 characters.", err=True)
        raise typer.Exit(2)
    return pw


@app.command("add")
def add_user(
    username: str = typer.Argument(..., help="Login username (unique)."),
    display_name: str | None = typer.Option(None, "--display-name", help="Human-readable name."),
    password: str | None = typer.Option(
        None, "--password", help="Password (otherwise prompted). Useful for non-TTY install."
    ),
) -> None:
    """Create a new analyst account."""
    pw = _read_password("Password: ", confirm=True, supplied=password)
    with Session(get_engine(), expire_on_commit=False) as s:
        try:
            user = auth_service.create_user(
                s, username=username, password=pw, display_name=display_name
            )
            s.commit()
            user_display, user_id = user.username, user.id
        except auth_service.UserExistsError:
            typer.echo(f"User {username!r} already exists.", err=True)
            raise typer.Exit(1) from None
    console.print(f"[green]Created user[/] {user_display} (id={user_id}).")


@app.command("list")
def list_users() -> None:
    """List all analyst accounts."""
    with Session(get_engine()) as s:
        users = auth_service.list_users(s)
    table = Table(show_header=True, header_style="bold")
    table.add_column("id", justify="right")
    table.add_column("username")
    table.add_column("display_name")
    table.add_column("created_at")
    table.add_column("disabled_at")
    for u in users:
        table.add_row(
            str(u.id),
            u.username,
            u.display_name or "",
            u.created_at.isoformat(timespec="seconds"),
            u.disabled_at.isoformat(timespec="seconds") if u.disabled_at else "",
        )
    console.print(table)


@app.command("passwd")
def change_password(
    username: str = typer.Argument(...),
    password: str | None = typer.Option(None, "--password"),
) -> None:
    """Change a user's password."""
    pw = _read_password("New password: ", confirm=True, supplied=password)
    with Session(get_engine()) as s:
        try:
            auth_service.set_password(s, username=username, new_password=pw)
            s.commit()
        except auth_service.UserNotFoundError:
            typer.echo(f"No such user: {username!r}", err=True)
            raise typer.Exit(1) from None
    console.print(f"[green]Password updated[/] for {username}.")
