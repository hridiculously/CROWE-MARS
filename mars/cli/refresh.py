"""`mars refresh-sanctions` — re-pull the OFAC SDN list."""

from __future__ import annotations

import typer
from rich.console import Console
from sqlmodel import Session

from mars.db import get_engine
from mars.screening.ofac_sdn import OFACSDN

console = Console()


def run(
    from_fixture: bool = typer.Option(
        False,
        "--from-fixture",
        envvar="MARS_OFAC_FIXTURE",
        help="Read the SDN XML from a local file path (env var MARS_OFAC_FIXTURE) "
        "instead of fetching the live URL. Used in CI and tests.",
    ),
) -> None:
    sdn = OFACSDN()
    with Session(get_engine()) as s:
        result = sdn.refresh(s, from_fixture=from_fixture)
        s.commit()
    console.print(
        f"[green]OFAC SDN refresh complete[/] — snapshot {result.snapshot_id} | "
        f"records={result.record_count} | added={result.added_count} | "
        f"removed={result.removed_count} | changed={result.changed_count}"
    )
