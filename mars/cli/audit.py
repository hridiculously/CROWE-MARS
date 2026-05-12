"""`mars audit` subcommands."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from sqlmodel import Session

from mars.audit.service import export_case, verify_chain
from mars.db import get_engine

app = typer.Typer(help="Inspect and export the audit log.")
console = Console()


@app.command("verify")
def verify(
    from_id: int | None = typer.Option(None, "--from-id", help="Skip rows with id < this value."),
) -> None:
    """Walk the audit log, recompute hashes, report the first divergence (if any)."""
    with Session(get_engine()) as s:
        report = verify_chain(s, from_id=from_id)
    if report.ok:
        console.print(f"[green]OK[/] — {report.entries_checked} entries, chain valid.")
        return
    console.print(
        f"[red]CHAIN BROKEN[/] at entry id={report.broken_at_id}\n"
        f"  expected prev_hash: {report.expected_prev_hash}\n"
        f"  actual prev_hash:   {report.actual_prev_hash}\n"
        f"  checked: {report.entries_checked} rows"
    )
    raise typer.Exit(1)


@app.command("export")
def export(
    case_id: int = typer.Argument(..., help="Case session ID."),
    fmt: str = typer.Option("json", "--format", help="pdf | csv | json"),
    out: Path | None = typer.Option(None, "--out", help="Output file (defaults to stdout/binary)."),
) -> None:
    """Export a case bundle (decisions + evidence + audit chain)."""
    with Session(get_engine()) as s:
        blob = export_case(s, case_id, fmt=fmt)  # type: ignore[arg-type]
    if out is None:
        if fmt == "json":
            sys.stdout.write(blob.decode("utf-8"))
        else:
            sys.stdout.buffer.write(blob)
        return
    out.write_bytes(blob)
    console.print(f"[green]Wrote[/] {out} ({len(blob):,} bytes, format={fmt})")
