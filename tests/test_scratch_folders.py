from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from cc_blackbox import project_slug
from cc_blackbox.paths import claude_tmp_root, session_folder_number
from conftest import Machine, sid, write_records
from typer.testing import CliRunner

from cc_session_tools.cli import app

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="liveness and fake processes need Linux")
needs_permissions = pytest.mark.skipif(os.geteuid() == 0, reason="root can read everything")

runner = CliRunner()

MARKER = ".session-id.txt"
TOUCHED_AT = 1794150000


def invoke(*args: str) -> Any:
    """Run the command on the test's own temp dir. Without ``--tmp-dir`` it would also look in the real ``/tmp``."""
    return runner.invoke(app, ["scratch-folders", "--tmp-dir", tempfile.gettempdir(), *args])


def json_of(*args: str) -> dict[str, dict[str, Any]]:
    """The rows by the folder's name: the session id or the number."""
    result = invoke("--json", *args)
    assert result.exit_code == 0, result.output
    return {Path(row["path"]).name: row for row in json.loads(result.stdout)}


def transcript(machine: Machine, name: str) -> Path:
    record = {"type": "user", "timestamp": "2026-11-08T12:00:00.000Z", "message": {"content": "hi"}}
    path = write_records(machine.project_dir("work") / f"{sid(name)}.jsonl", [record])
    os.utime(path, (TOUCHED_AT, TOUCHED_AT))
    return path


def number(name: str) -> str:
    return session_folder_number(sid(name))


def tree() -> dict[Path, int]:
    """Every path under the temp dir, with its modification time."""
    return {p: p.lstat().st_mtime_ns for p in Path(tempfile.gettempdir()).rglob("*")}


@pytest.fixture
def folders(machine: Machine) -> dict[str, Path]:
    """One folder of each kind: of a running session, of ended ones with a missing, a present and a contradicting
    marker, and of a session nobody knows."""
    machine.session("work", "runs")
    found = {"runs": machine.scratchpad("runs", numbered=True).parent}
    for name in ("ended", "marked", "contradicted"):
        transcript(machine, name)
        found[name] = machine.scratchpad(name, numbered=name != "ended").parent
    (found["marked"] / MARKER).write_text(sid("marked") + "\n")
    (found["contradicted"] / MARKER).write_text(sid("another") + "\n")
    found["unknown"] = machine.scratchpad("unknown", numbered=True).parent
    return found


def test_json_shape(folders: dict[str, Path]) -> None:
    rows = json_of()

    assert len(rows) == 5
    assert rows[sid("ended")] == {
        "path": str(folders["ended"]),
        "session_id": sid("ended"),
        "session_id_source": "path",
        "running": False,
        "session_last_touched_at": "2026-11-08T15:00:00+00:00",
        "marker": "missing",
    }
    assert rows[number("runs")]["running"] is True
    assert rows[number("runs")]["session_id_source"] == "hash"
    assert rows[number("runs")]["session_last_touched_at"] is None
    assert rows[number("marked")]["marker"] == "present"


def test_what_is_not_known_is_null(folders: dict[str, Path]) -> None:
    rows = json_of()
    unknown = {"session_id": None, "session_id_source": None, "running": None, "session_last_touched_at": None}
    assert rows[number("unknown")] == {"path": str(folders["unknown"]), **unknown, "marker": "missing"}
    assert rows[number("contradicted")] == {
        "path": str(folders["contradicted"]),
        **unknown,
        "marker": "contradicts",
    }


def test_a_session_without_a_transcript_is_not_known_to_have_ended(machine: Machine) -> None:
    machine.scratchpad("no-transcript")
    row = json_of()[sid("no-transcript")]
    assert row["session_id"] == sid("no-transcript")
    assert row["running"] is None and row["session_last_touched_at"] is None


def test_the_table_shows_every_folder(folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "400")  # the paths of a test are long, and a longer one than the column wraps
    result = invoke()
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert len(lines) == 6
    [unknown] = [line for line in lines if number("unknown") in line]
    assert unknown.split()[1:] == ["?", "?", "?", "missing"]
    assert result.stderr == "5 folders; markers: 1 contradicts, 3 missing, 1 present\n"


def test_listing_writes_nothing(folders: dict[str, Path]) -> None:
    before = tree()
    json_of()
    assert tree() == before


def test_no_folders_is_an_empty_array(machine: Machine) -> None:
    assert json_of() == {}
    result = invoke()
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "No session folders found\n")


def test_tmp_dir_replaces_the_discovered_dirs_and_is_repeatable(folders: dict[str, Path], tmp_path: Path) -> None:
    other = tmp_path / "other"
    root = claude_tmp_root(tmpdir=other)
    (root / "s" / number("ended") / "scratchpad").mkdir(parents=True)

    result = runner.invoke(app, ["scratch-folders", "--json", "--tmp-dir", str(other)])
    assert [row["path"] for row in json.loads(result.stdout)] == [str(root / "s" / number("ended"))]
    assert len(json_of("--tmp-dir", str(other))) == 6


def test_tmp_dir_expands_the_home_dir(machine: Machine) -> None:
    (claude_tmp_root(tmpdir=machine.home / "tmp") / "s" / number("x")).mkdir(parents=True)
    # A shell leaves the ~ of --tmp-dir=~/tmp as it is.
    result = runner.invoke(app, ["scratch-folders", "--json", "--tmp-dir=~/tmp"])
    assert result.exit_code == 0, result.output
    assert len(json.loads(result.stdout)) == 1


# --- markers ---


def test_write_markers_writes_the_missing_ones_and_reports_the_contradicting(folders: dict[str, Path]) -> None:
    rows = json_of("--write-markers")

    assert {name: row["marker"] for name, row in rows.items()} == {
        number("runs"): "missing",
        sid("ended"): "written",
        number("marked"): "present",
        number("contradicted"): "contradicts",
        number("unknown"): "missing",
    }
    assert (folders["ended"] / MARKER).read_text() == sid("ended") + "\n"
    assert not (folders["runs"] / MARKER).exists()
    assert (folders["contradicted"] / MARKER).read_text() == sid("another") + "\n"
    assert not (folders["unknown"] / MARKER).exists()
    assert json_of()[sid("ended")]["marker"] == "present"


def test_markers_are_written_only_for_sessions_that_ended(machine: Machine) -> None:
    machine.session("work", "runs")
    transcript(machine, "ended")
    # The path names the session of each folder, but no transcript says that the third one ended.
    paths = {name: machine.scratchpad(name).parent for name in ("runs", "ended", "in-doubt")}
    for path in paths.values():
        os.utime(path, (TOUCHED_AT, TOUCHED_AT))
    before = tree()

    def seen(*args: str) -> dict[str, tuple[Any, Any, Any]]:
        rows = json_of(*args)
        return {name: tuple(rows[sid(name)][key] for key in ("session_id", "running", "marker")) for name in paths}

    left_alone = {"runs": (sid("runs"), True, "missing"), "in-doubt": (sid("in-doubt"), None, "missing")}
    assert seen("--write-markers", "--dry-run") == {**left_alone, "ended": (sid("ended"), False, "would_write")}
    assert tree() == before
    assert seen("--write-markers") == {**left_alone, "ended": (sid("ended"), False, "written")}
    # The one new file, and no folder with a new modification time.
    changed = {path for path, mtime in tree().items() if before.get(path) != mtime}
    assert changed == {paths["ended"] / MARKER}


def test_the_write_markers_table_has_only_the_written_and_the_contradicting(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "400")
    result = invoke("--write-markers")
    assert result.exit_code == 0, result.output
    assert [line.split()[-1] for line in result.stdout.splitlines()[1:]].count("written") == 1
    assert str(folders["contradicted"]) in result.stdout
    assert str(folders["marked"]) not in result.stdout and str(folders["unknown"]) not in result.stdout
    assert "1 contradicts, 2 missing, 1 present, 1 written" in result.stderr


@pytest.mark.parametrize("form", [[], ["--json"]])
def test_a_dry_run_shows_the_same_and_writes_nothing(folders: dict[str, Path], form: list[str]) -> None:
    before = tree()
    dry = invoke("--write-markers", "--dry-run", *form)
    assert dry.exit_code == 0, dry.output
    assert tree() == before

    real = invoke("--write-markers", *form)
    if form:
        assert dry.stdout.replace("would_write", "written") == real.stdout
    else:
        columns = [line.replace("would_write", "written").split() for line in dry.stdout.splitlines()]
        assert columns == [line.split() for line in real.stdout.splitlines()]


def test_a_dry_run_without_write_markers_is_refused(folders: dict[str, Path]) -> None:
    result = invoke("--dry-run", "--json")
    assert (result.exit_code, result.stdout) == (2, "")
    assert "--dry-run needs --write-markers" in result.stderr


@needs_permissions
def test_a_marker_that_cannot_be_written_fails_after_the_others(machine: Machine, folders: dict[str, Path]) -> None:
    transcript(machine, "also-ended")
    other = machine.scratchpad("also-ended", numbered=True).parent
    folders["ended"].chmod(0o500)
    try:
        result = invoke("--write-markers", "--json")
    finally:
        folders["ended"].chmod(0o700)
    assert (result.exit_code, result.stdout) == (1, "")
    assert f"cannot write the marker of {folders['ended']}" in result.stderr
    assert "1 markers could not be written, 1 were written" in result.stderr
    assert (other / MARKER).exists()


# --- failures: no answer instead of an incomplete one ---


def _unreadable(path: Callable[[Machine], Path]) -> Callable[[Machine], None]:
    return lambda machine: path(machine).chmod(0)


def _write(path: Path, content: str) -> None:
    path.write_text(content)


BREAKAGES: dict[str, Callable[[Machine], None]] = {
    "auth-switch config": _unreadable(lambda m: m.home / ".claude" / "auth-switch.yaml"),
    "profile dir": _unreadable(lambda m: m.config_dir("lab")),
    "sessions registry": _unreadable(lambda m: m.config_dir("work") / "sessions"),
    "config without profiles": lambda m: _write(m.home / ".claude" / "auth-switch.yaml", ""),
    "session record": _unreadable(lambda m: next(iter(m.records.values()))),
    "projects dir": _unreadable(lambda m: m.config_dir("work") / "projects"),
    "transcript dir": _unreadable(lambda m: m.project_dir("work")),
    "temp root": _unreadable(lambda m: claude_tmp_root()),
    "numbered folders": _unreadable(lambda m: claude_tmp_root() / "s"),
    "project's folders": _unreadable(lambda m: claude_tmp_root() / project_slug(m.home / "elsewhere")),
}


@needs_permissions
@pytest.mark.parametrize("extra", [[], ["--json"], ["--json", "--write-markers"]])
@pytest.mark.parametrize("broken", BREAKAGES)
def test_what_cannot_be_read_fails_the_command(
    machine: Machine, folders: dict[str, Path], broken: str, extra: list[str]
) -> None:
    BREAKAGES[broken](machine)
    try:
        result = invoke(*extra)
    finally:
        # Give the rights back, so that pytest can delete the dir.
        subprocess.run(["chmod", "-R", "u+rwX", str(machine.home), tempfile.gettempdir()], check=True)
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr.startswith("Error: ")
    assert not (folders["ended"] / MARKER).exists()


@pytest.mark.parametrize("content", ['{"pid": 1', "[]", '{"pid": 1}'])
def test_a_broken_record_of_a_running_session_fails_the_command(
    machine: Machine, folders: dict[str, Path], content: str
) -> None:
    [(pid, record)] = machine.records.items()
    record.write_text(content.replace("1", str(pid)))
    result = invoke("--json")
    assert (result.exit_code, result.stdout) == (1, "")
    assert str(record) in result.stderr


def test_half_written_settings_fail_the_command(machine: Machine) -> None:
    """They can name the temp dir, so they matter only without ``--tmp-dir``. The command fails before it looks for
    folders, so this never lists the real ``/tmp``."""
    _write(machine.config_dir("work") / "settings.json", '{"env": {')
    result = runner.invoke(app, ["scratch-folders", "--json"])
    assert (result.exit_code, result.stdout) == (1, "")
    assert "settings.json" in result.stderr


def test_without_any_profile_the_command_fails(isolated_home: Path) -> None:
    result = invoke("--json")
    assert (result.exit_code, result.stdout) == (1, "")
    assert "no Claude Code profile" in result.stderr


@pytest.mark.parametrize("directory", ["", "missing"])
def test_a_tmp_dir_that_is_not_there_fails(folders: dict[str, Path], tmp_path: Path, directory: str) -> None:
    result = invoke("--json", "--tmp-dir", str(tmp_path / directory) if directory else "")
    assert (result.exit_code, result.stdout) == (1, "")
    assert "--tmp-dir" in result.stderr


# --- from cron ---


def test_it_works_with_a_minimal_environment(machine: Machine, folders: dict[str, Path]) -> None:
    command = shutil.which("cc-session-tools", path=str(Path(sys.executable).parent))
    assert command is not None
    result = subprocess.run(
        [command, "scratch-folders", "--json", "--tmp-dir", tempfile.gettempdir()],
        env={"HOME": str(machine.home), "PATH": "/usr/bin:/bin"},
        cwd="/",
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    )
    assert {Path(row["path"]) for row in json.loads(result.stdout)} == set(folders.values())
