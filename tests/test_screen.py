from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.screen import Classification, Option, classify, parse, plain_lines

FIXTURES = Path(__file__).parent / "fixtures" / "screen"

# Captured with `tmux capture-pane -p -e` from throwaway Claude Code 2.1.325 sessions, one per state, and from 2.1.339
# and 2.1.353 ones, named with a `-2-1-339` or `-2-1-353` suffix where a 2.1.325 capture of the same screen exists.
EXPECTED = {
    "busy-spinner-tip": Classification("busy"),
    "busy-streaming": Classification("busy"),
    "busy-thinking": Classification("busy"),
    "busy-tool": Classification("busy"),
    "busy-typed": Classification("busy"),
    "busy-thinking-2-1-339": Classification("busy"),
    "busy-tool-2-1-339": Classification("busy"),
    # Claude Code 2.1.353 draws the glyph in grey 240, and the first second's spinner line has no `(…)` yet.
    "busy-thinking-2-1-353": Classification("busy"),
    # AskUserQuestion with one single-select question: a generic dialog, titled by the question's header.
    "ask-user-question": Classification("dialog", "Ask · Color"),
    # One multi-select question: checkboxes in the labels and a `Submit` row without a number.
    "ask-user-question-multi": Classification("dialog", "Ask · Fruits"),
    "ask-user-question-multi-toggled": Classification("dialog", "Ask · Fruits"),
    # The selection moved onto the `Submit` row, whose text starts further right than the glyph's usual space.
    "ask-user-question-multi-submit": Classification("dialog", "Ask · Fruits"),
    # `/exit` while a background shell runs.
    "dialog-exit-background": Classification("dialog", "Background work is running"),
    "dialog-imports": Classification("dialog", "Allow external CLAUDE.md file imports?"),
    "dialog-mcp": Classification("dialog", "New MCP server found in this project: ccst-dummy"),
    # Claude Code 2.1.339 offers `Esc to reject` here instead of `Esc to cancel`.
    "dialog-mcp-2-1-339": Classification("dialog", "New MCP server found in this project: dummy"),
    # Claude Code 2.1.353 writes the footer in lower case: `enter to confirm · esc to reject`.
    "dialog-mcp-2-1-353": Classification("dialog", "New MCP server found in this project: ccst-live-dummy"),
    "dialog-model-picker": Classification("dialog", "Select model"),
    "dialog-trust": Classification("dialog", "Accessing workspace:"),
    "dialog-trust-2-1-339": Classification("dialog", "Accessing workspace:"),
    # Claude Code 2.1.353 retitled the trust dialog and writes its footer in lower case.
    "dialog-trust-2-1-353": Classification("dialog", "Trust this folder?"),
    # A folder with a `.mcp.json`: the trust dialog gains a line about it.
    "dialog-trust-with-mcp": Classification("dialog", "Accessing workspace:"),
    "permission-bash": Classification("permission_prompt", "Bash command"),
    "permission-bash-2-1-339": Classification("permission_prompt", "Bash command"),
    # The footer in lower case: `tab to amend · esc to cancel`.
    "permission-bash-2-1-353": Classification("permission_prompt", "Bash command"),
    # A pane of 60 columns: the third choice wraps onto a second line.
    "permission-bash-60col": Classification("permission_prompt", "Bash command"),
    # The Write tool creating a file, in a pane wide enough for every choice on one line.
    "permission-edit": Classification("permission_prompt", "Create file"),
    # A pane of 100 columns: the second choice wraps onto a second line.
    "permission-edit-narrow": Classification("permission_prompt", "Create file"),
    "permission-edit-2-1-353": Classification("permission_prompt", "Create file"),
    "plan-approval": Classification("plan_approval", "Ready to code?"),
    # Claude Code 2.1.353 ends the footer with `· esc to cancel`, and names the plan file after the plan.
    "plan-approval-2-1-353": Classification("plan_approval", "Ready to code?"),
    # A plan longer than the pane: the dialog clips the plan and keeps its title.
    "plan-approval-long-plan": Classification("plan_approval", "Ready to code?"),
    # A pane of 16 lines: the title line ends with the scroll arrow.
    "plan-approval-scroll-arrow": Classification("plan_approval", "Ready to code?"),
    # Claude Code 2.1.339 ends the footer with `· Esc to cancel`, which the generic dialog rule also matches.
    "plan-approval-esc-footer": Classification("plan_approval", "Ready to code?"),
    "plan-approval-narrow": Classification("plan_approval", "Ready to code?"),
    # A pane of 70 columns: the footer shortens the plan file path with `…`.
    "plan-approval-70col": Classification("plan_approval", "Ready to code?"),
    "plan-approval-long-esc-footer": Classification("plan_approval", "Ready to code?"),
    "plan-approval-feedback-selected": Classification("plan_approval", "Ready to code?"),
    # Built from a plain-text capture without escape sequences of a pane of 392 columns, where this dialog first read as
    # `dialog`. The dialog structure is as captured; the plan body is replaced with made-up text of the same shape.
    "plan-approval-esc-footer-plain": Classification("plan_approval", "Ready to code?"),
    "prompt-empty-after-interrupt": Classification("prompt_empty"),
    "prompt-empty-after-interrupt-cursor": Classification("prompt_empty"),
    "prompt-empty-after-turn": Classification("prompt_empty"),
    "prompt-empty-placeholder": Classification("prompt_empty"),
    "prompt-empty-placeholder-nostatusline": Classification("prompt_empty"),
    "prompt-empty-placeholder-2-1-339": Classification("prompt_empty"),
    # Claude Code 2.1.353 draws the placeholder in grey 240 instead of dim.
    "prompt-empty-placeholder-2-1-353": Classification("prompt_empty"),
    "prompt-empty-plan-mode": Classification("prompt_empty"),
    "prompt-empty-shell-running": Classification("prompt_empty"),
    "prompt-empty-shell-running-2-1-339": Classification("prompt_empty"),
    "prompt-empty-suggestion": Classification("prompt_empty"),
    "prompt-empty-vim-insert": Classification("prompt_empty"),
    # Wrong, and a known gap: vim NORMAL mode takes the keys as commands. See the test below.
    "prompt-empty-vim-normal": Classification("prompt_empty"),
    "prompt-has-input": Classification("prompt_has_input"),
    "prompt-has-input-2-1-339": Classification("prompt_has_input"),
    "prompt-has-input-2-1-353": Classification("prompt_has_input"),
    "prompt-has-input-image": Classification("prompt_has_input"),
    "prompt-has-input-paste": Classification("prompt_has_input"),
    "prompt-has-input-placeholder-lookalike": Classification("prompt_has_input"),
    "prompt-has-input-vim-normal": Classification("prompt_has_input"),
    "prompt-has-input-slash-menu": Classification("prompt_has_input"),
    "prompt-multiline": Classification("prompt_has_input"),
    "unknown-bash-mode": Classification("unknown"),
    # A pane of 12 lines: the title is gone, and of the choices only the selected one is drawn.
    "unknown-plan-approval-no-title": Classification("unknown"),
    # The shell after Claude Code exited.
    "unknown-shell": Classification("unknown"),
    "unknown-transcript-view": Classification("unknown"),
    "unknown-typed-spaces": Classification("unknown"),
}

# The cursor, (#{cursor_x}, #{cursor_y}), recorded with the capture.
CURSORS = {
    "prompt-empty-after-interrupt-cursor": (2, 79),
    "prompt-empty-suggestion": (2, 79),
    "unknown-typed-spaces": (5, 79),
    "prompt-empty-vim-insert": (2, 79),
    "prompt-empty-vim-normal": (2, 79),
    "prompt-has-input-vim-normal": (11, 79),
    # Captured before the cursor was recorded. Every empty prompt captured since, and the live contract test, has the
    # cursor right after the glyph.
    "prompt-empty-after-interrupt": (2, 79),
    "prompt-empty-after-turn": (2, 78),
    "prompt-empty-placeholder": (2, 78),
    "prompt-empty-placeholder-nostatusline": (2, 79),
    "prompt-empty-shell-running": (2, 78),
    "prompt-empty-placeholder-2-1-339": (2, 46),
    "prompt-empty-plan-mode": (2, 46),
    "prompt-empty-shell-running-2-1-339": (2, 46),
    "prompt-has-input-2-1-339": (23, 46),
    "busy-thinking-2-1-353": (2, 81),
    "prompt-empty-placeholder-2-1-353": (2, 81),
    "prompt-has-input-2-1-353": (12, 81),
}
EMPTY = [name for name, c in EXPECTED.items() if c.state == "prompt_empty"]

RULE = "─" * 40


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.ansi").read_text(encoding="utf-8")


def test_every_fixture_has_an_expectation() -> None:
    assert sorted(path.stem for path in FIXTURES.glob("*.ansi")) == sorted(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_a_captured_screen_is_classified(name: str) -> None:
    assert classify(fixture(name), CURSORS.get(name)) == EXPECTED[name]


@pytest.mark.parametrize("name", EMPTY)
def test_an_empty_prompt_without_the_cursor_after_the_glyph_is_unknown(name: str) -> None:
    x, y = CURSORS[name]
    assert classify(fixture(name)).state == "unknown"
    assert classify(fixture(name), (x + 3, y)).state == "unknown"
    assert classify(fixture(name), (x, y - 1)).state == "unknown"


def test_vim_normal_mode_shows_the_footer_of_a_session_without_vim_mode() -> None:
    """Why NORMAL mode reads as ``prompt_empty``: its screen differs from INSERT mode only in the footer, which loses
    ``-- INSERT --`` and then looks like the footer of a session without vim mode."""
    insert = plain_lines(fixture("prompt-empty-vim-insert"))
    normal = plain_lines(fixture("prompt-empty-vim-normal"))
    assert insert[-1].split() == ["--", "INSERT", "--", "⏸", "manual", "mode", "on", "·", "←", "for", "agents"]
    assert normal[-1].split() == ["⏸", "manual", "mode", "on", "·", "?", "for", "shortcuts"]
    assert plain_lines(fixture("prompt-empty-after-interrupt-cursor"))[-1] == normal[-1]


def test_typed_spaces_are_told_from_an_empty_prompt_only_by_the_cursor() -> None:
    assert classify(fixture("unknown-typed-spaces"), (2, 79)).state == "prompt_empty"


def test_the_placeholder_and_the_same_text_typed_differ_only_in_the_dim_attribute() -> None:
    placeholder = plain_lines(fixture("prompt-empty-placeholder"))
    typed = plain_lines(fixture("prompt-has-input-placeholder-lookalike"))
    assert any(line.startswith('❯ Try "create a util logging.py that..."') for line in placeholder)
    assert any(line.startswith('❯ Try "create a util logging.py that..."') for line in typed)


@pytest.mark.parametrize("name", [name for name, c in EXPECTED.items() if c.title is None])
def test_a_prompt_box_captured_without_escape_sequences_is_unknown(name: str) -> None:
    assert classify("\n".join(plain_lines(fixture(name))), CURSORS.get(name)).state == "unknown"


@pytest.mark.parametrize("name", [name for name, c in EXPECTED.items() if c.title is not None])
def test_dialogs_are_recognised_without_escape_sequences(name: str) -> None:
    assert classify("\n".join(plain_lines(fixture(name)))) == EXPECTED[name]


PLAN_OPTIONS: list[tuple[str | None, str, bool]] = [
    ("1", "Yes, and use auto mode", True),
    ("2", "Yes, manually approve edits", False),
    ("3", "Tell Claude what to change", False),
]
TRUST_OPTIONS: list[tuple[str | None, str, bool]] = [
    (None, "No, exit", True),
    (None, "Yes, I trust this folder", False),
]
BASH_OPTIONS: list[tuple[str | None, str, bool]] = [
    ("1", "Yes", True),
    ("2", "Yes, and don’t ask again for: chmod 600 *", False),
    ("3", "Yes, and switch to auto mode · auto mode handles these prompts for you", False),
    ("4", "No", False),
]
EDIT_OPTIONS: list[tuple[str | None, str, bool]] = [
    ("1", "Yes", True),
    (
        "2",
        "Yes, and switch to accept edits (auto-approve file edits and common file commands)"
        " for this session (shift+tab)",
        False,
    ),
    ("3", "No", False),
]
OPTIONS: dict[str, list[tuple[str | None, str, bool]]] = {
    "ask-user-question": [("1", "Red", True), ("2", "Blue", False), ("3", "Type something else", False)],
    "ask-user-question-multi": [
        ("1", "[ ] Apple", True),
        ("2", "[ ] Pear", False),
        ("3", "[ ] Plum", False),
        ("4", "[ ] Type something else", False),
        (None, "Submit", False),
    ],
    "ask-user-question-multi-submit": [
        ("1", "[ ] Apple", False),
        ("2", "[ ] Pear", False),
        ("3", "[ ] Plum", False),
        ("4", "[ ] Type something else", False),
        (None, "Submit", True),
    ],
    "ask-user-question-multi-toggled": [
        ("1", "[✔] Apple", True),
        ("2", "[ ] Pear", False),
        ("3", "[ ] Plum", False),
        ("4", "[ ] Type something else", False),
        (None, "Submit", False),
    ],
    "dialog-exit-background": [
        ("1", "Exit and stop tasks", True),
        ("2", "Move to background and exit", False),
        ("3", "Stay", False),
    ],
    "dialog-trust": TRUST_OPTIONS,
    "dialog-trust-2-1-339": TRUST_OPTIONS,
    "dialog-trust-2-1-353": TRUST_OPTIONS,
    "dialog-trust-with-mcp": TRUST_OPTIONS,
    "dialog-mcp": [
        (None, "Use this MCP server", False),
        (None, "Use this and all future MCP servers in this project", False),
        (None, "Continue without using this MCP server", True),
    ],
    "dialog-mcp-2-1-353": [
        (None, "Use this MCP server", False),
        (None, "Use this and all future MCP servers in this project", False),
        (None, "Continue without using this MCP server", True),
    ],
    "dialog-mcp-2-1-339": [
        (None, "Use this MCP server", False),
        (None, "Use this and all future MCP servers in this project", False),
        (None, "Continue without using this MCP server", True),
    ],
    "dialog-imports": [(None, "No, disable external imports", True), (None, "Yes, allow external imports", False)],
    "dialog-model-picker": [
        ("1", "Default (recommended)  Opus 5.5 · Best for everyday, complex tasks", False),
        ("2", "Opus 5.5               For complex work and everyday tasks", False),
        ("3", "Fable 5.2              For your toughest challenges", False),
        ("4", "Sonnet 5.5             Most efficient for simpler tasks", False),
        ("5", "Haiku 5.5 ✔            Fastest for quick answers", True),
    ],
    "permission-bash": BASH_OPTIONS,
    "permission-bash-2-1-339": BASH_OPTIONS,
    "permission-bash-2-1-353": BASH_OPTIONS,
    "permission-bash-60col": BASH_OPTIONS,
    "permission-edit": EDIT_OPTIONS,
    "permission-edit-narrow": EDIT_OPTIONS,
    "permission-edit-2-1-353": EDIT_OPTIONS,
    "plan-approval": PLAN_OPTIONS,
    "plan-approval-2-1-353": PLAN_OPTIONS,
    "plan-approval-long-plan": PLAN_OPTIONS,
    "plan-approval-scroll-arrow": PLAN_OPTIONS,
    "plan-approval-esc-footer": PLAN_OPTIONS,
    "plan-approval-narrow": PLAN_OPTIONS,
    "plan-approval-70col": PLAN_OPTIONS,
    "plan-approval-long-esc-footer": PLAN_OPTIONS,
    "plan-approval-feedback-selected": [
        ("1", "Yes, and use auto mode", False),
        ("2", "Yes, manually approve edits", False),
        ("3", "Tell Claude what to change", True),
    ],
    "plan-approval-esc-footer-plain": PLAN_OPTIONS,
}


def test_every_dialog_fixture_has_its_options() -> None:
    dialogs = [name for name, c in EXPECTED.items() if c.state in ("dialog", "permission_prompt", "plan_approval")]
    assert sorted(OPTIONS) == sorted(dialogs)


@pytest.mark.parametrize("name", sorted(OPTIONS))
def test_a_dialog_lists_its_options(name: str) -> None:
    expected = tuple(Option(key, label, selected) for key, label, selected in OPTIONS[name])
    assert classify(fixture(name)).options == expected
    assert classify("\n".join(plain_lines(fixture(name)))).options == expected


@pytest.mark.parametrize("name", [name for name, c in EXPECTED.items() if c.title is None])
def test_a_screen_that_is_no_dialog_has_no_options(name: str) -> None:
    assert classify(fixture(name), CURSORS.get(name)).options is None


def plan_dialog(
    *, title: str = "Ready to code?", footer: str = "ctrl+g to edit in Vim · .claude/plans/a-plan.md"
) -> str:
    return (
        f"{'▔' * 40}\n"
        f"   {title}\n"
        "   Here is Claude's plan:\n"
        "   ❯ 1. Not an option: a line of the plan that looks like one\n"
        "     2. Another line of the plan\n"
        "   Claude has written up a plan and is ready to execute. Would you like to proceed?\n"
        "\n"
        "   ❯ 1. Yes, auto-accept edits\n"
        "     2. Yes, manually approve edits\n"
        "\n"
        f"   {footer}\n"
    )


@pytest.mark.parametrize(
    "footer",
    [
        "ctrl+g to edit in Vim · .claude/plans/a-plan.md",
        "ctrl+g to edit in Vim · .claude/plans/a-plan.md · Esc to cancel",
    ],
)
def test_the_options_of_a_plan_approval_come_after_its_question(footer: str) -> None:
    found = classify(plan_dialog(footer=footer))
    assert found == Classification("plan_approval", "Ready to code?")
    assert found.options == (
        Option("1", "Yes, auto-accept edits", True),
        Option("2", "Yes, manually approve edits", False),
    )


@pytest.mark.parametrize(
    "screen",
    [
        plan_dialog(title="Ready to ship?"),
        plan_dialog(title="Ready to code? →"),
        plan_dialog(footer="Esc to go back"),
        plan_dialog().replace("Would you like to proceed?", "Proceed?"),
        plan_dialog().replace("▔" * 40, ""),
        plan_dialog().replace("   ❯ 1. Yes", "     1. Yes"),
    ],
)
def test_a_plan_approval_that_lacks_any_part_is_unknown(screen: str) -> None:
    assert classify(screen).state == "unknown"


def test_a_dialog_that_shows_the_plan_footer_text_without_the_plan_title_is_no_plan_approval() -> None:
    screen = (
        f"{'─' * 40}\n"
        " Bash command\n"
        " echo 'Would you like to proceed?'\n"
        " Do you want to proceed?\n"
        " ❯ 1. Yes\n"
        "   2. No\n"
        "\n"
        " ctrl+g to edit in Vim\n"
        " Esc to cancel\n"
    )
    assert classify(screen) == Classification("permission_prompt", "Bash command")


@pytest.mark.parametrize(
    ("footer", "state"),
    [
        ("Esc to cancel", "dialog"),
        ("esc to cancel", "dialog"),
        ("enter to confirm · esc to reject", "dialog"),
        ("esc to interrupt", "unknown"),
        ("enter to confirm · esc to interrupt", "unknown"),
    ],
)
def test_the_esc_hint_of_a_dialog_footer_is_read_in_either_case_but_never_as_the_busy_hint(
    footer: str, state: str
) -> None:
    """Claude Code 2.1.353 writes the footer hints in lower case, the same case as the ``esc to interrupt`` of a busy
    session, which closes no dialog."""
    screen = f"{'─' * 40}\n Pick one\n ❯ Yes\n   No\n\n {footer}\n"
    assert classify(screen).state == state


def test_a_selection_below_a_description_keeps_the_choices_above_it() -> None:
    screen = (
        f"{'─' * 40}\n"
        "  Ask · Color\n"
        "  Which color do you pick?\n"
        "    1. Red\n"
        "       Pick red\n"
        "  ❯ 2. Blue\n"
        "       Pick blue\n"
        "    3. Type something else\n"
        "\n"
        "  ↑/↓ to navigate · Enter to select · Esc to cancel\n"
    )
    assert classify(screen).options == (
        Option("1", "Red", False),
        Option("2", "Blue", True),
        Option("3", "Type something else", False),
    )


def test_a_line_under_a_label_that_fits_its_line_is_no_part_of_the_label() -> None:
    """A description at the label's column reads like the rest of a wrapped label. Only a label that left no room on
    its line for the next word continues on the next line."""
    rule = "─" * 60
    fits = (
        f"{rule}\n Bash command\n Do you want to proceed?\n ❯ 1. Yes, and keep going\n      on this\n   2. No\n\n"
        " Esc to cancel\n"
    )
    assert classify(fits).options == (Option("1", "Yes, and keep going", True), Option("2", "No", False))
    long = "Yes, and keep going until every step of it is done."
    wraps = fits.replace("Yes, and keep going", long)
    assert classify(wraps).options == (Option("1", f"{long} on this", True), Option("2", "No", False))


def test_a_wrapped_hint_under_a_plan_choice_is_no_part_of_its_label() -> None:
    """In a pane of about 43 columns or fewer, the plan dialog's ``shift+tab to approve with this feedback`` wraps."""
    screen = (
        f"{'─' * 43}\n"
        " Ready to code?\n\n Here is Claude's plan:\n  Do a thing.\n\n"
        "  Would you like to proceed?\n\n"
        "  ❯ 1. Yes, and use auto mode\n"
        "    2. Yes, manually approve edits\n"
        "    3. Tell Claude what to change\n"
        "       shift+tab to approve with this\n"
        "       feedback\n\n"
        "  ctrl+g to edit in Vim · …x.md · Esc to cancel\n"
    )
    assert classify(screen).options == tuple(Option(key, label, selected) for key, label, selected in PLAN_OPTIONS)


def test_a_grey_description_under_a_label_that_reaches_the_edge_is_no_part_of_the_label() -> None:
    """AskUserQuestion draws a choice's description at the label's column, in grey. The rest of a wrapped label keeps
    the label's color."""
    label = "An option whose label nearly fills the whole line ok"
    screen = (
        f"{'─' * 60}\n  Ask · Color\n  Which do you pick?\n\n"
        f"  \x1b[38;5;105m❯\x1b[39m \x1b[38;5;241m1.\x1b[39m \x1b[38;5;105m{label}\x1b[39m\n"
        "       \x1b[38;5;241mPick this one\x1b[39m\n"
        "    \x1b[38;5;241m2.\x1b[39m Blue\n"
        "       \x1b[38;5;241mPick blue\x1b[39m\n\n"
        "  \x1b[38;5;241m↑/↓ to navigate · Enter to select · Esc to cancel\x1b[39m\n"
    )
    assert classify(screen).options == (Option("1", label, True), Option("2", "Blue", False))


def test_a_numbered_line_that_breaks_the_run_of_the_choices_is_no_choice() -> None:
    screen = (
        f"{'─' * 80}\n A dialog\n"
        "   1. step from body\n"
        "      more body text\n"
        " ❯ 1. Yes\n   2. No\n\n Enter to confirm · Esc to cancel\n"
    )
    assert classify(screen).options == (Option("1", "Yes", True), Option("2", "No", False))


@pytest.mark.parametrize("picked", ["   ❯ picked", "   ❯    picked"])
def test_a_selection_glyph_in_the_command_text_is_no_selection(picked: str) -> None:
    rule, dashes = "─" * 80, "╌" * 80
    lines = [rule, " Bash command", dashes, " cat <<'EOF'", picked, " EOF", dashes, " Do you want to proceed?"]
    screen = "\n".join([*lines, " ❯ 1. Yes", "   2. No", " Esc to cancel · Tab to amend", ""])
    assert classify(screen).options == (Option("1", "Yes", True), Option("2", "No", False))


def test_a_numbered_line_above_an_unnumbered_selection_is_no_choice_without_checkboxes() -> None:
    """Only a multi-select draws an unnumbered row, ``Submit``, under numbered choices, and its labels have
    checkboxes."""
    lines = ["─" * 80, " Accessing workspace:", "   1. read files", "      deeper", " ❯ No, exit", "   Yes, I trust"]
    screen = "\n".join([*lines, " Enter to confirm · Esc to cancel", ""])
    assert classify(screen).options == (Option(None, "No, exit", True), Option(None, "Yes, I trust", False))


def esc_dialog(footer: str) -> str:
    return f"{'─' * 40}\n A dialog\n ❯ First\n   Second\n\n {footer}\n"


@pytest.mark.parametrize(
    "footer",
    [
        "Enter to confirm · Esc to cancel",
        "Enter to confirm · Esc to reject",
        "Esc to cancel · Tab to amend",
        "↑/↓ to navigate · Enter to select · Esc to cancel",
        # The multi-select AskUserQuestion.
        "↑/↓ to navigate · Space to toggle · Esc to cancel",
    ],
)
def test_a_dialog_footer_is_a_line_of_hints_with_an_esc_hint(footer: str) -> None:
    assert classify(esc_dialog(footer)) == Classification("dialog", "A dialog")


@pytest.mark.parametrize(
    "footer",
    [
        # Plan or transcript text at the bottom of the screen that mentions the key inside a sentence.
        "Press Esc to cancel the run, or wait for it.",
        "A plan step: when the user presses Esc to cancel · the export stops.",
        "- Esc to cancel",
        "Enter to confirm · press Esc to cancel",
        # Running sessions show this under the prompt box, in lower case.
        "⏸ manual mode on · esc to interrupt",
        "Enter to confirm",
    ],
)
def test_a_line_that_only_mentions_the_esc_key_is_no_dialog_footer(footer: str) -> None:
    assert classify(esc_dialog(footer)).state == "unknown"


def test_a_plan_approval_without_its_title_and_with_the_esc_footer_is_unknown() -> None:
    """``unknown-plan-approval-no-title-esc-footer``: derived from the 2.1.325 fixture of a 12-line pane, with the
    ``· Esc to cancel`` that Claude Code 2.1.339 adds to the footer. The generic dialog rule must not take the plan
    dialog's footer, or this screen reads as a ``dialog`` titled by whatever line is left at its top."""
    screen = fixture("unknown-plan-approval-no-title").replace("foamy-nygaard.md", "foamy-nygaard.md · Esc to cancel")
    assert "· Esc to cancel" in screen
    assert classify(screen) == Classification("unknown")


def box(prompt_line: str, *, above: str = "", footer: str = "  ⏸ manual mode on") -> str:
    return f"{above}\n\x1b[38;5;245m{RULE}\n{prompt_line}\n\x1b[38;5;245m{RULE}\x1b[39m\n{footer}\n"


def test_a_prompt_with_dim_and_plain_text_mixed_is_unknown() -> None:
    assert classify(box("\x1b[39m❯ typed \x1b[2msuggested\x1b[0m")).state == "unknown"


def test_a_prompt_glyph_in_an_unknown_color_is_unknown() -> None:
    assert classify(box("\x1b[38;5;199m❯ \x1b[39m")).state == "unknown"


def test_a_spinner_above_the_box_is_busy_whatever_the_glyph() -> None:
    above = "✶ Pondering… (12s · ↑ 2.1k tokens · esc to interrupt)"
    assert classify(box("\x1b[39m❯ ", above=above)).state == "busy"


def test_a_finished_turn_line_above_the_box_is_not_a_spinner() -> None:
    assert classify(box("\x1b[39m❯ ", above="✻ Cooked for 10s · done 12:24"), (2, 2)).state == "prompt_empty"


def test_dimmed_text_under_the_glyph_line_is_unknown() -> None:
    assert classify(box("\x1b[39m❯ \x1b[2mTry this\x1b[0m"), (2, 2)).state == "prompt_empty"
    assert classify(box("\x1b[39m❯ \x1b[2mTry this\n  and that\x1b[0m"), (2, 2)).state == "unknown"


def test_a_prompt_echoed_in_the_history_is_not_the_prompt_box() -> None:
    screen = f"\x1b[39m❯ an earlier prompt\n● an answer\n{RULE}\n  Showing detailed transcript · ctrl+o to toggle\n"
    assert classify(screen).state == "unknown"


def test_a_prompt_box_with_more_than_a_footer_below_it_is_unknown() -> None:
    footer = "\n".join(f"line {index}" for index in range(10))
    assert classify(box("\x1b[39m❯ ", footer=footer)).state == "unknown"


def test_a_screen_that_shows_both_a_prompt_box_and_a_dialog_is_unknown() -> None:
    dialog = "  Pick one\n  ❯ 1. Yes\n    2. No\n  Esc to cancel"
    assert classify(f"{RULE}\n{dialog}\n").state == "dialog"
    assert classify(box("\x1b[39m❯ ", footer=dialog)).state == "unknown"


def test_a_dialog_without_a_selection_is_unknown() -> None:
    screen = f"{RULE}\n  Some notice\n\n  Press any key\n\n  Enter to confirm · Esc to cancel\n"
    assert classify(screen).state == "unknown"


def test_numbered_options_without_a_permission_question_are_a_dialog() -> None:
    screen = f"{RULE}\n Pick one\n ❯ 1. First\n   2. Second\n Esc to cancel\n"
    assert classify(screen) == Classification("dialog", "Pick one")


@pytest.mark.parametrize("text", ["", "\n\n", "$ ls\nfile.txt\n$ "])
def test_an_empty_or_foreign_screen_is_unknown(text: str) -> None:
    assert classify(text).state == "unknown"


def test_attributes_carry_over_from_one_line_to_the_next() -> None:
    lines = parse("\x1b[2;38;5;241mab\ncd\x1b[22;39me\x1b[38:2:1:2:3mf")
    assert [(c.char, c.fg, c.dim) for c in lines[1]] == [
        ("c", "5;241", True),
        ("d", "5;241", True),
        ("e", None, False),
        ("f", "2;1;2;3", False),
    ]


def test_plain_lines_drop_escapes_trailing_whitespace_and_trailing_empty_lines() -> None:
    assert plain_lines("\x1b[1ma \x1b]8;;https://x\x1b\\b\x1b]8;;\x1b\\  \n\n  \n") == ["a b"]
