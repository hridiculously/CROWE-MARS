"""`mars screen` — run a screening from the terminal.

Phase 1 wires this to OFAC SDN only. News pipeline lights up in Phase 2.
"""

from __future__ import annotations

import json
import sys
from datetime import date as date_type

import typer
from rich.console import Console
from rich.table import Table
from sqlmodel import Session

from mars.audit import service as audit_service
from mars.auth import service as auth_service
from mars.cases.models import CaseSession, Subject
from mars.db import get_engine
from mars.logging import get_logger
from mars.screening.service import screen_subject

log = get_logger(__name__)
console = Console()


def run(
    name: str = typer.Option(..., "--name", help="Subject full name (any script)."),
    dob: str | None = typer.Option(None, "--dob", help="Date of birth YYYY-MM-DD."),
    country: str | None = typer.Option(None, "--country", help="ISO-3166 alpha-2 country code."),
    company_no: str | None = typer.Option(None, "--company-no"),
    alias: list[str] | None = typer.Option(None, "--alias", help="Known alias. Repeatable."),
    as_user: str = typer.Option(
        ..., "--as", "--as-user", help="Username running this screen (audit-logged)."
    ),
    output_format: str = typer.Option("table", "--format", help="table | json"),
) -> None:
    """Screen a subject against the OFAC SDN list (Phase 1) + adverse media (Phase 2)."""
    parsed_dob = date_type.fromisoformat(dob) if dob else None

    snapshot: list[dict] = []
    with Session(get_engine(), expire_on_commit=False) as s:
        user = auth_service.get_user(s, as_user)
        if user is None:
            typer.echo(f"No such user: {as_user!r}. Create one with `mars users add`.", err=True)
            raise typer.Exit(1)
        user_id = user.id

        subject = Subject(
            name=name,
            dob=parsed_dob,
            country=country,
            company_no=company_no,
            aliases_json=json.dumps(alias) if alias else None,
            submitted_by=user_id,  # type: ignore[arg-type]
        )
        s.add(subject)
        s.flush()
        case = CaseSession(subject_id=subject.id)  # type: ignore[arg-type]
        s.add(case)
        s.flush()

        results = screen_subject(s, subject=subject, case_id=case.id)  # type: ignore[arg-type]

        # Snapshot before commit — these become detached afterwards.
        for r in results:
            snapshot.append(
                {
                    "rank": r.rank,
                    "bucket": r.bucket,
                    "confidence": r.confidence,
                    "why_matched": r.why_matched,
                    "signals": json.loads(r.signals_json),
                }
            )

        audit_service.append_entry(
            s,
            actor_user_id=user_id,
            action="screen",
            case_id=case.id,
            payload={
                "subject": {
                    "name": name,
                    "dob": dob,
                    "country": country,
                    "company_no": company_no,
                    "aliases": alias or [],
                },
                "result_count": len(snapshot),
                "buckets": {
                    bucket: sum(1 for r in snapshot if r["bucket"] == bucket)
                    for bucket in ("high", "medium", "low")
                },
            },
        )
        s.commit()

    if output_format == "json":
        json.dump(snapshot, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return

    if not snapshot:
        console.print("[yellow]No results above the Low bucket threshold.[/]")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("#", justify="right")
    table.add_column("Bucket")
    table.add_column("Conf")
    table.add_column("Why matched")
    for r in snapshot:
        bucket_color = {"high": "red", "medium": "yellow", "low": "blue"}.get(r["bucket"], "")
        table.add_row(
            str(r["rank"]),
            f"[{bucket_color}]{r['bucket']}[/]" if bucket_color else r["bucket"],
            f"{r['confidence']:.2f}",
            r["why_matched"],
        )
    console.print(table)
