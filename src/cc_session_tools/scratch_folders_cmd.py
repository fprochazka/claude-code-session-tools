"""The ``cc-session-tools scratch-folders`` command: which session each per-session temp folder belongs to.

cc-blackbox finds the folders and their sessions. Cleanup scripts delete files because of the JSON, so an answer is
printed only when it is complete: every failure exits with 1 before anything goes to stdout, and whatever is not known
stays ``null``.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from collections.abc import Sequence
from typing import Any

import typer
from cc_blackbox import SessionFolder, SessionFoldersError, list_session_folders, write_session_marker
from rich.table import Table
from rich.text import Text

from .console import build_console
from .timefmt import time_ago

WRITTEN = "written"
WOULD_WRITE = "would_write"


def folder_json(folder: SessionFolder, marker: str) -> dict[str, Any]:
    """The JSON object of one folder. The keys are the contract that ``--json`` documents; keep them stable."""
    touched = folder.session_last_touched_at
    return {
        "path": str(folder.path),
        "session_id": folder.session_id,
        "session_id_source": folder.session_id_source,
        "running": folder.running,
        "session_last_touched_at": touched.isoformat() if touched is not None else None,
        "marker": marker,
    }


def _print_table(rows: Sequence[tuple[SessionFolder, str]]) -> None:
    table = Table(show_lines=False, box=None, pad_edge=False)
    table.add_column("Folder", overflow="fold")
    for header in ("Session", "Known by", "Running", "Session last touched", "Marker"):
        table.add_column(header, no_wrap=True)
    unknown = Text("?", style="dim")
    for folder, marker in rows:
        touched = folder.session_last_touched_at
        table.add_row(
            Text(str(folder.path)),
            Text(folder.session_id) if folder.session_id is not None else unknown,
            Text(folder.session_id_source or ""),
            unknown if folder.running is None else Text("yes" if folder.running else "no"),
            Text(time_ago(touched)) if touched is not None else unknown,
            Text(marker, style="red" if marker == "contradicts" else ""),
        )
    build_console().print(table)


def _write_markers(folders: Sequence[SessionFolder], *, dry_run: bool) -> list[str]:
    """Write the missing markers of ended sessions, and return the state of each folder's marker after that. A marker
    that cannot be written does not stop the others; the command fails at the end.

    A write gives the folder of a running session, or of one not known to have ended, a new modification time, which
    restarts the age that temp dir cleaners such as systemd-tmpfiles go by. So those folders are left alone.
    """
    markers: list[str] = []
    failed = 0
    for folder in folders:
        marker: str = folder.marker
        if marker == "missing" and folder.session_id is not None and folder.running is False:
            try:
                if dry_run:
                    marker = WOULD_WRITE
                elif write_session_marker(folder):
                    marker = WRITTEN
            except OSError as exc:
                failed += 1
                typer.echo(f"Error: cannot write the marker of {folder.path}: {exc}", err=True)
        markers.append(marker)
    if failed:
        typer.echo(f"Error: {failed} markers could not be written, {markers.count(WRITTEN)} were written", err=True)
        raise typer.Exit(code=1)
    return markers


def scratch_folders(
    as_json: bool = typer.Option(False, "--json", help="Print every folder as a JSON array."),
    write_markers: bool = typer.Option(
        False,
        "--write-markers",
        help="Write the session id into .session-id.txt in every folder of an ended session whose id is known and that "
        "has no such file. Folders of running sessions, and of those not known to have ended, are left alone. An "
        "existing file is never changed. The table then shows only the written and the contradicting markers.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="With --write-markers: show what would be written, and write nothing."
    ),
    tmp_dir: list[str] = typer.Option(
        None,
        "--tmp-dir",
        metavar="DIR",
        help="Look only in this temp dir, the one that holds claude-<uid>/, instead of those that Claude Code uses "
        "here. Repeatable.",
        show_default=False,
    ),
) -> None:
    """List Claude Code's per-session temp folders, with the session each belongs to and whether it runs.

    A folder holds a session's scratchpad or the output of its background tasks. Session last touched describes the
    session, not the folder. A ? in the table, null in the JSON, means that it is not known. When something it needs
    cannot be read, the command exits with 1 and prints no list, because a running session could be missing from it.
    """
    if dry_run and not write_markers:
        typer.echo("Error: --dry-run needs --write-markers", err=True)
        raise typer.Exit(code=2)
    for directory in tmp_dir or ():
        # Also catches the empty value of an unset shell variable, which would mean the current directory.
        if not os.path.isdir(os.path.expanduser(directory)):
            typer.echo(f"Error: --tmp-dir: {directory!r} is not a directory that can be read", err=True)
            raise typer.Exit(code=1)
    try:
        folders = list_session_folders(tmp_dirs=tmp_dir or None)
    except SessionFoldersError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    markers = _write_markers(folders, dry_run=dry_run) if write_markers else [f.marker for f in folders]
    rows = list(zip(folders, markers, strict=True))
    if as_json:
        sys.stdout.write(json.dumps([folder_json(f, m) for f, m in rows], indent=2, ensure_ascii=False) + "\n")
        return
    shown = [row for row in rows if row[1] in (WRITTEN, WOULD_WRITE, "contradicts")] if write_markers else rows
    if shown:
        _print_table(shown)
    counts = ", ".join(f"{n} {marker.replace('_', ' ')}" for marker, n in sorted(Counter(markers).items()))
    typer.echo(f"{len(rows)} folders; markers: {counts}" if rows else "No session folders found", err=True)
