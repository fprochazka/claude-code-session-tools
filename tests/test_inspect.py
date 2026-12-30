from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from cc_blackbox import project_slug
from conftest import (
    Machine,
    RealTmux,
    compact_boundary,
    cost_state,
    fake_tmux,
    log_start,
    response,
    screen_tmux,
    sid,
    stamp,
    write_records,
)
from typer.testing import CliRunner

from cc_session_tools.cli import app
from cc_session_tools.inspection import INSPECT_KEYS, LIVE_ONLY_KEYS

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="liveness and fake processes need Linux")

runner = CliRunner()

LIST_ACTIVE_KEYS = [
    "profile",
    "profile_config_dir",
    "profile_source",
    "address",
    "pid",
    "session_id",
    "name",
    "name_source",
    "role",
    "status",
    "waiting_for",
    "kind",
    "entrypoint",
    "version",
    "started_at",
    "updated_at",
    "last_activity_at",
    "last_record_at",
    "cwd",
    "launch_cwd",
    "git_branch",
    "git_worktree_root",
    "git_repo_root",
    "tmux_pane",
    "tmux_socket",
    "tmux_state",
    "tmux_live",
    "tmux_recorded",
    "messaging_socket",
    "messaging_address",
    "can_receive_messages",
    "peer_protocol",
    "peer_features",
    "bridge_session_id",
    "scratchpad_dir",
    "scratchpad_dir_inferred",
    "scratchpad_dirs",
    "transcript_path",
    "cost",
    "context_window",
    "record_path",
    "alive",
    "raw",
]


@pytest.fixture(autouse=True)
def no_tmux(fake_bin: Path) -> None:
    fake_tmux(fake_bin, [])


def invoke(*args: str) -> Any:
    return runner.invoke(app, ["inspect", *args])


def json_of(*args: str) -> Any:
    result = invoke(*args, "--json")
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def ended(
    machine: Machine,
    profile: str,
    key: str,
    *,
    names: list[str],
    cwds: list[str] | None = None,
    pid: int | None = None,
    role: str | None = None,
    age_days: float = 1,
    tail: list[dict[str, Any]] | None = None,
) -> Path:
    """Write the transcript of an ended session ``key`` that was named ``names`` in turn, with an auth-switch start log
    when ``pid`` is given, and ``tail`` as its last records. The file's mtime is ``age_days`` ago."""
    cwds = cwds or [str(machine.home / "proj")]
    session_id = sid(key)
    project = machine.config_dir(profile) / "projects" / project_slug(cwds[0])
    project.mkdir(parents=True, exist_ok=True)
    started = time.time() - age_days * 86400
    records: list[dict[str, Any]] = []
    for index, cwd in enumerate(cwds):
        records.append(
            {
                "type": "user",
                "sessionId": session_id,
                "cwd": cwd,
                "gitBranch": f"branch-{index}",
                "version": "2.1.322",
                "entrypoint": "cli",
                "timestamp": stamp(started),
                "message": {"role": "user", "content": f"prompt {index}"},
            }
        )
    for name in names:
        records.append({"type": "custom-title", "customTitle": name, "sessionId": session_id})
        records.append({"type": "agent-name", "agentName": name, "sessionId": session_id})
    path = write_records(project / f"{session_id}.jsonl", records + (tail or []))
    if pid is not None:
        log = project / session_id / "auth-switch-profile-starts.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        start = {
            "v": 1,
            "ts": int(started * 1000),
            "session_id": session_id,
            "pid": pid,
            "source": "startup",
            "profile": profile,
            "config_dir": str(machine.config_dir(profile)),
            "cwd": cwds[0],
        }
        if role is not None:
            start.update(role=role, role_prompt=f"/roles/{role}.md", role_prompt_mode="append")
        log.write_text(json.dumps(start) + "\n")
    os.utime(path, (started, started))
    return path


def test_the_json_keys_are_list_active_plus_the_ended_session_fields() -> None:
    assert [k for k in INSPECT_KEYS if k in LIST_ACTIVE_KEYS] == LIST_ACTIVE_KEYS
    assert set(INSPECT_KEYS) - set(LIST_ACTIVE_KEYS) == {
        "state",
        "title",
        "title_source",
        "profile_starts",
        "resume_command",
        "plan",
    }


def test_an_ended_session_shows_the_role_of_its_last_start(machine: Machine) -> None:
    ended(machine, "work", "roled", names=["roled"], pid=4242, role="dispatcher")
    data = json_of("roled")
    assert data["role"] == "dispatcher"
    [start] = data["profile_starts"]
    assert (start["role"], start["role_prompt"], start["role_prompt_mode"]) == (
        "dispatcher",
        "/roles/dispatcher.md",
        "append",
    )
    result = invoke("roled")
    assert result.exit_code == 0, result.output
    assert "pid 4242  startup  work  role dispatcher (prompt append)" in result.stdout
    assert json_of(str(sid("roled")))["role"] == "dispatcher"


def test_a_session_without_a_role_has_null(machine: Machine) -> None:
    ended(machine, "work", "plain", names=["plain"], pid=4343)
    data = json_of("plain")
    assert data["role"] is None
    assert data["profile_starts"][0]["role"] is None


# --- running sessions ---


def test_a_running_session_by_id_prefix_name_address_and_pid(machine: Machine) -> None:
    pid = machine.session("work", "target")
    machine.session("work", "other")
    session_id = sid("target")
    for query in (session_id, session_id[:8], "target", "work/target", f"work/pid:{pid}", str(pid)):
        data = json_of(query)
        assert data["pid"] == pid, query
        assert data["state"] == "running"
    assert list(data) == list(INSPECT_KEYS)
    assert data["alive"] is True
    assert data["resume_command"] == f"claude-work --resume {session_id}"


def test_a_running_session_shows_the_role_of_the_newest_start_of_its_process(machine: Machine) -> None:
    pid = machine.session("work", "worker")
    write_records(machine.project_dir("work") / f"{sid('worker')}.jsonl", [response(time.time() - 60)])
    log_start(machine.project_dir("work"), sid("worker"), 1794100000000, pid=pid, role="worker")
    log_start(machine.project_dir("work"), sid("worker"), 1794100001000, pid=pid, source="clear", role="reviewer")
    data = json_of("worker")
    assert data["role"] == "reviewer"
    assert [s["role"] for s in data["profile_starts"]] == ["worker", "reviewer"]


def test_a_running_session_in_text(machine: Machine) -> None:
    machine.session("lab", "target")
    result = invoke("target")
    assert result.exit_code == 0, result.output
    keys = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
    assert keys[:3] == ["state", "profile", "profile_config_dir"]
    assert "tmux_live" in keys and "messaging_address" in keys and "raw" not in keys


def test_an_ambiguous_running_name_lists_the_candidates(machine: Machine) -> None:
    first = machine.session("work", "twin", sessionId=sid("twin-1"))
    second = machine.session("lab", "twin", sessionId=sid("twin-2"))
    result = invoke("twin")
    assert result.exit_code == 1
    assert "2 sessions match" in result.stderr
    assert f"pid {first}" in result.stderr and f"pid {second}" in result.stderr
    assert json_of("lab/twin")["pid"] == second


def test_a_running_session_found_by_an_old_name_is_running(machine: Machine) -> None:
    pid = machine.session("work", "new-name", sessionId=sid("renamed"))
    ended(machine, "work", "renamed", names=["old-name", "new-name"])
    data = json_of("old-name")
    assert data["state"] == "running"
    assert data["pid"] == pid


# --- ended sessions ---


def test_an_ended_session_by_id_and_prefix(machine: Machine) -> None:
    home = machine.home
    path = ended(
        machine, "work", "gone", names=["first", "last"], cwds=[str(home / "proj"), str(home / "proj" / "wt")], pid=4242
    )
    session_id = sid("gone")
    for query in (session_id, session_id[:6]):
        data = json_of(query)
        assert data["state"] == "ended"
        assert data["session_id"] == session_id
    assert list(data) == list(INSPECT_KEYS)
    assert data["profile"] == "work"
    assert data["profile_source"] == "log"
    assert data["address"] == "work/last"
    assert data["name"] == "last"
    assert data["title"] == "last"
    assert data["launch_cwd"] == str(home / "proj")
    assert data["cwd"] == str(home / "proj" / "wt")
    assert data["git_branch"] == "branch-1"
    assert data["transcript_path"] == str(path)
    assert data["alive"] is False
    assert data["started_at"] is not None
    assert [(s["pid"], s["source"], s["profile"]) for s in data["profile_starts"]] == [(4242, "startup", "work")]
    assert data["resume_command"] == f"claude-work --resume {session_id}"
    assert all(data[key] is None for key in LIVE_ONLY_KEYS)


def test_an_ended_session_reports_its_last_response_apart_from_its_last_record_and_its_cost(machine: Machine) -> None:
    now = time.time()
    login = {"type": "system", "subtype": "local_command", "timestamp": stamp(now - 600), "content": "/login"}
    ended(machine, "work", "gone", names=["x"], tail=[response(now - 7200), cost_state(1.25), login])

    data = json_of("x")

    assert data["last_activity_at"] == f"{stamp(now - 7200)[:19]}+00:00"
    assert data["last_record_at"] == f"{stamp(now - 600)[:19]}+00:00"
    cost = data["cost"]
    assert cost["total_cost_usd"] == 1.25
    assert cost["duration_seconds"] == 5400.0
    assert cost["api_duration_seconds"] == 600.0
    assert cost["lines_added"] == 12 and cost["lines_removed"] == 3
    assert cost["model_usage"]["claude-opus-5-5"]["output_tokens"] == 1500
    text = invoke("x").stdout
    assert "$1.25, 1h30m run, 10m API, 30s tools, +12 -3 lines; recorded at its last exit" in text
    assert "before this run" not in text


def test_a_running_session_has_a_cost_only_after_an_exit_and_without_the_current_run(machine: Machine) -> None:
    cwd = machine.home / "proj"
    machine.session("work", "resumed", cwd=str(cwd))
    machine.session("work", "fresh", cwd=str(cwd))
    project = machine.config_dir("work") / "projects" / project_slug(cwd)
    first = {"type": "user", "cwd": str(cwd), "timestamp": stamp(time.time() - 60), "message": {"content": "hi"}}
    write_records(project / f"{sid('resumed')}.jsonl", [first, cost_state(2.0), response(time.time() - 30)])
    write_records(project / f"{sid('fresh')}.jsonl", [first, response(time.time() - 30)])

    assert json_of("resumed")["cost"]["total_cost_usd"] == 2.0
    assert "recorded at its last exit before this run, which is not included" in invoke("resumed").stdout
    assert json_of("fresh")["cost"] is None
    assert "it has not exited yet" in invoke("fresh").stdout


def test_an_ended_session_by_its_name_or_an_earlier_one(machine: Machine) -> None:
    ended(machine, "work", "gone", names=["first", "last"])
    for query in ("last", "first", "FIRST", "work/first"):
        assert json_of(query)["session_id"] == sid("gone"), query
    result = invoke("lab/first")
    assert result.exit_code == 1
    assert "no session matches 'lab/first'" in result.stderr


def test_an_ended_session_by_its_dead_pid(machine: Machine) -> None:
    ended(machine, "work", "gone", names=["x"], pid=999999)
    assert json_of("999999")["session_id"] == sid("gone")
    assert json_of("work/pid:999999")["session_id"] == sid("gone")
    assert invoke("lab/pid:999999").exit_code == 1


def test_names_and_pids_are_looked_up_within_the_window(machine: Machine) -> None:
    ended(machine, "work", "old", names=["ancient"], pid=999998, age_days=30)
    assert invoke("ancient").exit_code == 1
    assert invoke("999998").exit_code == 1
    assert json_of("ancient", "--days", "31")["session_id"] == sid("old")
    # A session id is looked up in every transcript.
    assert json_of(sid("old")[:8])["state"] == "ended"


def test_ambiguous_ended_sessions_are_listed(machine: Machine) -> None:
    ended(machine, "work", "one", names=["shared"])
    ended(machine, "lab", "two", names=["shared"])
    result = invoke("shared")
    assert result.exit_code == 1
    assert "2 ended sessions match 'shared' by name" in result.stderr
    assert sid("one") in result.stderr and sid("two") in result.stderr
    assert json_of("lab/shared")["session_id"] == sid("two")


def test_an_ended_session_without_an_auth_switch_profile_resumes_with_plain_claude(machine: Machine) -> None:
    ended(machine, "default", "plain", names=["plain-session"])
    data = json_of("plain-session")
    assert data["profile"] == "default"
    assert data["resume_command"] == f"claude --resume {sid('plain')}"
    assert data["profile_starts"] == []


def test_nothing_matches(machine: Machine) -> None:
    result = invoke("nothing")
    assert result.exit_code == 1
    assert "no session matches 'nothing'" in result.stderr
    assert result.stdout == ""


# --- --screen ---

SCREEN_FIXTURES = Path(__file__).parent / "fixtures" / "screen"


PANE = "%14\tmain\t3\t@14\t$1\tw1"


def test_screen_classifies_the_pane_and_keeps_the_other_keys(machine: Machine, fake_bin: Path) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    capture = (SCREEN_FIXTURES / "dialog-trust.ansi").read_text(encoding="utf-8")
    screen_tmux(fake_bin, pane_pid=pid, capture=capture, panes=[PANE])
    data = json_of("target", "--screen")
    assert list(data) == [*INSPECT_KEYS, "screen"]
    screen = data["screen"]
    assert (screen["state"], screen["title"], screen["reason"], screen["pane"]) == (
        "dialog",
        "Accessing workspace:",
        None,
        "%14",
    )
    assert screen["captured_at"] is not None
    assert screen["options"] == [
        {"key": None, "label": "No, exit", "selected": True},
        {"key": None, "label": "Yes, I trust this folder", "selected": False},
    ]
    assert screen["lines"][-1] == " Enter to confirm · Esc to cancel"
    assert len(screen["lines"]) <= 20
    assert "" not in [a or b for a, b in zip(screen["lines"], screen["lines"][1:], strict=False)]


def test_screen_in_text_prints_the_state_and_the_last_lines(machine: Machine, fake_bin: Path) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    capture = (SCREEN_FIXTURES / "prompt-has-input.ansi").read_text(encoding="utf-8")
    screen_tmux(fake_bin, pane_pid=pid, capture=capture, panes=[PANE])
    result = invoke("target", "--screen")
    assert result.exit_code == 0, result.output
    assert any(line.split() == ["screen", "prompt_has_input"] for line in result.stdout.splitlines())
    assert re.search(r"^Last \d+ lines of %14:$", result.stdout, re.MULTILINE)
    assert "❯ half typed text" in result.stdout


@pytest.mark.parametrize(
    ("cursor", "cursor_after", "state"),
    [("2 79", None, "prompt_empty"), ("5 79", None, "unknown"), ("2 79", "3 79", "unknown")],
)
def test_screen_takes_an_empty_prompt_only_with_the_cursor_after_the_glyph(
    machine: Machine, fake_bin: Path, cursor: str, cursor_after: str | None, state: str
) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    capture = (SCREEN_FIXTURES / "prompt-empty-suggestion.ansi").read_text(encoding="utf-8")
    screen_tmux(fake_bin, pane_pid=pid, capture=capture, panes=[PANE], cursor=cursor, cursor_after=cursor_after)
    screen = json_of("target", "--screen")["screen"]
    assert (screen["state"], screen["reason"]) == (state, None)


def test_without_screen_there_is_no_screen_key(machine: Machine, fake_bin: Path) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    screen_tmux(fake_bin, pane_pid=pid, capture="", panes=[PANE])
    assert "screen" not in json_of("target")


@pytest.mark.parametrize(
    ("tmux", "pane_pid", "capture", "panes", "reason"),
    [
        (None, None, "", [PANE], "not_in_tmux"),
        ("main:@15.%15", None, "", [PANE], "pane_gone"),
        ("main:@14.%14", 1, "", [PANE], "pane_not_owned"),
        ("main:@14.%14", None, None, [PANE], "capture_failed"),
    ],
)
def test_screen_says_why_nothing_was_captured(
    machine: Machine,
    fake_bin: Path,
    tmux: str | None,
    pane_pid: int | None,
    capture: str | None,
    panes: list[str],
    reason: str,
) -> None:
    pid = machine.session("work", "target", tmux=tmux)
    screen_tmux(fake_bin, pane_pid=pane_pid or pid, capture=capture, panes=panes)
    screen = json_of("target", "--screen")["screen"]
    assert (screen["state"], screen["reason"], screen["lines"], screen["captured_at"]) == (
        "unknown",
        reason,
        None,
        None,
    )
    # Only a capture that failed was tried; every other reason is known before capturing.
    assert (fake_bin / "tmux-captured").exists() == (reason == "capture_failed")


def test_inspect_resolves_a_pane_on_another_tmux_server(
    machine: Machine, real_tmux: RealTmux, other_tmux: RealTmux
) -> None:
    real_tmux.new_session("alpha", "printf 'on the caller server'; sleep 600")
    live = other_tmux.new_session("live", "printf 'on the other server'; sleep 600")
    for _ in range(50):
        if "on the other server" in other_tmux.run("capture-pane", "-p", "-t", live):
            break
        time.sleep(0.1)
    machine.session_of(other_tmux.pane_pid(live), "work", "worker", tmux=other_tmux.recorded(live))

    data = json_of("worker", "--screen")
    assert (data["tmux_pane"], data["tmux_socket"], data["tmux_live"]["session"]) == ("%0", other_tmux.socket, "live")
    assert data["screen"]["reason"] is None
    assert "on the other server" in "\n".join(data["screen"]["lines"])


def test_screen_of_a_pane_the_session_does_not_run_in(machine: Machine, real_tmux: RealTmux) -> None:
    pane = real_tmux.new_session("alpha")
    machine.session("work", "stranger", tmux=real_tmux.recorded(pane))
    data = json_of("stranger", "--screen")
    assert (data["tmux_state"], data["tmux_live"]) == ("gone", None)
    assert (data["screen"]["reason"], data["screen"]["lines"]) == ("pane_not_owned", None)


# In copy mode tmux captures the screen under it, an empty prompt, while the keys sent to the pane go to copy mode.
@pytest.mark.parametrize("mode", ["1", "after-capture"])
def test_screen_of_a_pane_in_copy_mode_is_unknown(machine: Machine, fake_bin: Path, mode: str) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    capture = (SCREEN_FIXTURES / "prompt-empty-placeholder.ansi").read_text(encoding="utf-8")
    screen_tmux(fake_bin, pane_pid=pid, capture=capture, panes=[PANE], mode=mode)
    screen = json_of("target", "--screen")["screen"]
    assert (screen["state"], screen["reason"], screen["lines"], screen["captured_at"]) == (
        "unknown",
        "pane_in_mode",
        None,
        None,
    )


def test_screen_of_a_pane_that_closed_after_the_listing_is_gone(machine: Machine, fake_bin: Path) -> None:
    pid = machine.session("work", "target", tmux="main:@14.%14")
    screen_tmux(fake_bin, pane_pid=pid, capture="", panes=[PANE], vanish=True)
    data = json_of("target", "--screen")
    assert data["tmux_state"] == "present"
    screen = data["screen"]
    assert (screen["state"], screen["reason"], screen["lines"]) == ("unknown", "pane_gone", None)


def test_screen_of_an_unavailable_tmux(machine: Machine, fake_bin: Path) -> None:
    machine.session("work", "target", tmux="main:@14.%14")
    fake_tmux(fake_bin, [], exit_code=1)
    assert json_of("target", "--screen")["screen"]["reason"] == "tmux_unavailable"


def test_screen_of_an_ended_session(machine: Machine) -> None:
    ended(machine, "work", "gone", names=["gone-name"])
    screen = json_of(sid("gone"), "--screen")["screen"]
    assert screen == {
        "state": "unknown",
        "title": None,
        "options": None,
        "reason": "ended",
        "pane": None,
        "captured_at": None,
        "lines": None,
    }


def test_an_ended_session_reports_its_context_window_and_a_compaction(machine: Machine) -> None:
    now = time.time()
    ended(machine, "work", "full", names=["full"], tail=[response(now - 7200, used=150_000, model="claude-sonnet-4-5")])
    compacted = [response(now - 7200, used=90_000), compact_boundary(now - 60)]
    ended(machine, "work", "compacted", names=["compacted"], tail=compacted)

    window = json_of("full")["context_window"]
    assert (window["size"], window["used"], window["percent"], window["compacted"]) == (200_000, 150_000, 75, False)
    assert (window["model"], window["size_source"]) == ("claude-sonnet-4-5", "model_table")
    assert "150k/200k 75%  claude-sonnet-4-5, size from model_table" in invoke("full").stdout

    window = json_of("compacted")["context_window"]
    assert (window["used"], window["compacted"], window["measured_at"]) == (0, True, f"{stamp(now - 60)[:19]}+00:00")
    assert "0k/1M compacted  claude-opus-5-5" in invoke("compacted").stdout


# --- plan approval ---


def plan_attachment(kind: str, path: Path, epoch_seconds: float) -> dict[str, Any]:
    return {
        "type": "attachment",
        "slug": path.stem,
        "timestamp": stamp(epoch_seconds),
        "attachment": {"type": kind, "planFilePath": str(path), "planExists": kind != "plan_mode"},
    }


@pytest.mark.parametrize(
    ("capture", "expected"),
    [
        ("plan-approval", "plan approval"),
        ("plan-approval-esc-footer", "plan approval"),
        ("permission-bash", "permission prompt"),
        ("busy-tool", "permission prompt"),
    ],
)
def test_a_permission_prompt_whose_pane_shows_the_plan_dialog_waits_for_plan_approval(
    machine: Machine, fake_bin: Path, capture: str, expected: str
) -> None:
    pid = machine.session("work", "planner", status="waiting", waitingFor="permission prompt", tmux="main:@14.%14")
    screen_tmux(
        fake_bin, pane_pid=pid, capture=(SCREEN_FIXTURES / f"{capture}.ansi").read_text(encoding="utf-8"), panes=[PANE]
    )
    data = json_of("planner", "--screen")
    assert data["waiting_for"] == expected
    assert data["raw"]["waitingFor"] == "permission prompt"
    if capture.startswith("plan-approval"):
        assert (data["screen"]["state"], data["screen"]["title"]) == ("plan_approval", "Ready to code?")
        assert [o["key"] for o in data["screen"]["options"]] == ["1", "2", "3"]
        assert data["screen"]["options"][0] == {"key": "1", "label": "Yes, and use auto mode", "selected": True}


def test_a_permission_prompt_outside_tmux_keeps_the_record_value(machine: Machine) -> None:
    machine.session("work", "planner", status="waiting", waitingFor="permission prompt")
    assert json_of("planner")["waiting_for"] == "permission prompt"


def test_the_plan_file_of_a_running_session_comes_from_the_newest_plan_attachment(machine: Machine) -> None:
    machine.session("work", "planner")
    plans = machine.home / "elsewhere" / ".claude" / "plans"
    plans.mkdir(parents=True)
    old, new = plans / "an-old-plan.md", plans / "a-quiet-otter.md"
    new.write_text("1. Do the thing.\n")
    now = time.time()
    records = [
        plan_attachment("plan_mode", old, now - 600),
        plan_attachment("plan_mode_exit", old, now - 500),
        response(now - 400),
        plan_attachment("plan_mode", new, now - 300),
    ]
    write_records(machine.project_dir("work") / f"{sid('planner')}.jsonl", records)
    plan = json_of("planner")["plan"]
    assert plan["file"] == str(new)
    assert plan["slug"] == "a-quiet-otter"
    assert plan["exists"] is True
    assert plan["sha256"] == hashlib.sha256(b"1. Do the thing.\n").hexdigest()
    assert plan["modified_at"] is not None


def test_the_plan_file_of_an_ended_session_and_a_missing_file(machine: Machine) -> None:
    gone = machine.home / "proj" / ".claude" / "plans" / "a-missing-plan.md"
    ended(machine, "work", "planned", names=["planned"], tail=[plan_attachment("plan_mode", gone, time.time() - 60)])
    assert json_of("planned")["plan"] == {
        "file": str(gone),
        "slug": "a-missing-plan",
        "exists": False,
        "sha256": None,
        "modified_at": None,
    }


def test_a_session_that_never_planned_has_no_plan(machine: Machine) -> None:
    ended(machine, "work", "plain", names=["plain"])
    assert json_of("plain")["plan"] is None


def test_the_text_shows_the_scratchpads_only_when_there_are_two(machine: Machine) -> None:
    machine.session("work", "target")
    numbered = machine.scratchpad("target", numbered=True)
    text = invoke("target").stdout
    assert "scratchpad_dirs" not in text
    assert "True (not confirmed by the session's own record)" in text

    per_project = machine.scratchpad("target")
    text = "".join(invoke("target").stdout.split())
    assert f"scratchpad_dirs{per_project}{numbered}" in text


def test_an_ended_session_has_no_scratchpads(machine: Machine) -> None:
    ended(machine, "work", "gone", names=["gone"])
    data = json_of(sid("gone"))
    assert data["scratchpad_dir"] is None and data["scratchpad_dirs"] is None
    assert "scratchpad_dirs" not in invoke(sid("gone")).stdout
