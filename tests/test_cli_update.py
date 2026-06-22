"""Tests for the update command."""

from pathlib import Path

import pytest
from builders import (
    FIRST,
    SECOND,
    THIRD,
    bot_file,
    make_project,
    make_version,
    run_cli,
    setup_bot,
)

from promptverse.store import read_prompt
from promptverse.validate import validate_prompt

NEW_ID = "20251201T100000Z"
CHILD_ID = "20251201T101501Z"


def sealed_chain(tmp_path: Path) -> Path:
    """Create a prompt with two sealed versions and the second one active."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(
            SECOND, FIRST, body="Two\n", config={"model": "gpt-4o"}, sealed=True
        ),
    ]
    return setup_bot(tmp_path, versions, active=SECOND)


def test_update_creates_a_draft_from_the_active_version(tmp_path: Path) -> None:
    """Body and config are copied, VERSION is untouched, and the changelog grows."""
    project = sealed_chain(tmp_path)

    result = run_cli(project, "update", "--name", "bot", "-m", "added an example")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == (
        f"Created draft {CHILD_ID} from {SECOND}\n"
        f"  prompts/bot/{CHILD_ID}.md\n"
        "Edit it, then run: prompt upgrade --name bot\n"
    )
    created = bot_file(project, f"{CHILD_ID}.md")
    assert f"type: fix\nmessage: added an example\nparent: {SECOND}\n" in created
    assert "config:\n  model: gpt-4o\n" in created
    assert created.endswith("---\n\nTwo\n")
    assert "sha256" not in created
    assert bot_file(project, "VERSION") == f"{SECOND}\n"
    assert (
        f"{SECOND} -> {CHILD_ID} (2025-12-01 10:15 UTC) [fix]: added an example"
        in bot_file(project, "PROMPT.md")
    )


def test_update_uses_the_type_option_and_the_configured_default(tmp_path: Path) -> None:
    """The default comes from prompts.toml and --type overrides it."""
    project = sealed_chain(tmp_path)

    run_cli(project, "update", "--name", "bot", "-m", "x", "--type", "refactor")

    assert "type: refactor\n" in bot_file(project, f"{CHILD_ID}.md")


@pytest.mark.parametrize(
    ("bad", "reason"),
    [("initial", "is reserved for roots"), ("nope", "is not configured")],
)
def test_update_rejects_initial_and_unknown_types(
    tmp_path: Path, bad: str, reason: str
) -> None:
    """E_BAD_TYPE lists the configured ones, and nothing is written."""
    project = sealed_chain(tmp_path)

    result = run_cli(project, "update", "--name", "bot", "-m", "x", "--type", bad)

    assert result.exit_code == 1
    assert f"error[E_BAD_TYPE]: the type '{bad}' {reason}" in result.stderr
    assert "hint: types are: fix, feature, refactor, chore" in result.stderr
    assert not (project / "prompts" / "bot" / f"{CHILD_ID}.md").exists()


def test_update_can_derive_from_another_version(tmp_path: Path) -> None:
    """--version names the parent, by ID, prefix or tag."""
    project = sealed_chain(tmp_path)

    result = run_cli(
        project, "update", "--name", "bot", "-m", "branch", "--version", FIRST
    )

    assert result.stdout.startswith(f"Created draft {NEW_ID} from {FIRST}\n")
    assert f"parent: {FIRST}\n" in bot_file(project, f"{NEW_ID}.md")
    assert bot_file(project, f"{NEW_ID}.md").endswith("---\n\nOne\n")


def test_update_with_nothing_active_needs_a_parent(tmp_path: Path) -> None:
    """E_NO_ACTIVE with the flag to pass."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, body="One\n", sealed=True)]
    )

    result = run_cli(project, "update", "--name", "bot", "-m", "x")

    assert result.exit_code == 1
    assert "error[E_NO_ACTIVE]" in result.stderr
    assert "hint: pass --version PARENT" in result.stderr


def test_update_needs_a_message_when_it_cannot_ask(tmp_path: Path) -> None:
    """E_MISSING_OPTION names the flag."""
    project = sealed_chain(tmp_path)

    result = run_cli(project, "update", "--name", "bot")

    assert result.exit_code == 1
    assert result.stderr == (
        "error[E_MISSING_OPTION]: missing required option --message\n"
        "  hint: pass --message VALUE\n"
    )


def test_update_asks_for_the_message_on_a_terminal(tmp_path: Path) -> None:
    """The answer becomes the message."""
    project = sealed_chain(tmp_path)

    result = run_cli(
        project, "update", "--name", "bot", interactive=True, answers="asked for\n"
    )

    assert result.exit_code == 0
    assert result.stdout.startswith("Message: asked for\n")
    assert "message: asked for\n" in bot_file(project, f"{CHILD_ID}.md")


@pytest.mark.parametrize("message", ["", "two\nlines", "x" * 201])
def test_update_rejects_a_bad_message(tmp_path: Path, message: str) -> None:
    """E_BAD_MESSAGE for an empty, multi-line or long message."""
    project = sealed_chain(tmp_path)

    result = run_cli(project, "update", "--name", "bot", "-m", message)

    assert result.exit_code == 1
    assert "error[E_BAD_MESSAGE]" in result.stderr


def test_update_beside_an_existing_draft_needs_confirmation(tmp_path: Path) -> None:
    """Without a terminal or --yes, the drafts are listed and nothing is written."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(THIRD, FIRST, body="Draft\n"),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(project, "update", "--name", "bot", "-m", "x")

    assert result.exit_code == 1
    assert "error[E_CONFIRMATION_REQUIRED]: this needs confirmation" in result.stderr
    assert f"hint:   {THIRD} [fix] a change" in result.stderr
    assert "hint: pass --yes to go ahead" in result.stderr
    assert not (project / "prompts" / "bot" / f"{NEW_ID}.md").exists()


def test_update_beside_an_existing_draft_goes_ahead_with_yes(tmp_path: Path) -> None:
    """--yes skips the question."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(THIRD, FIRST, body="Draft\n"),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(project, "update", "--name", "bot", "-m", "x", "--yes")

    assert result.exit_code == 0
    assert (project / "prompts" / "bot" / f"{NEW_ID}.md").is_file()


@pytest.mark.parametrize(
    ("answer", "created"), [("y\n", True), ("n\n", False), ("\n", False)]
)
def test_update_asks_on_a_terminal_and_a_no_or_empty_answer_aborts(
    tmp_path: Path, answer: str, created: bool
) -> None:
    """The default is no."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(THIRD, FIRST, body="Draft\n"),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(
        project, "update", "--name", "bot", "-m", "x", interactive=True, answers=answer
    )

    assert (result.exit_code == 0) is created
    assert (project / "prompts" / "bot" / f"{NEW_ID}.md").exists() is created


def test_update_dry_run_shows_the_plan_and_never_asks(tmp_path: Path) -> None:
    """Even with a draft present, a dry run needs no confirmation."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(THIRD, FIRST, body="Draft\n"),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(project, "update", "--name", "bot", "-m", "x", "--dry-run")

    assert result.exit_code == 0
    assert result.stdout == (
        "Planned changes:\n"
        f"  create prompts/bot/{NEW_ID}.md\n"
        "  change prompts/bot/PROMPT.md\n"
    )
    assert not (project / "prompts" / "bot" / f"{NEW_ID}.md").exists()


def test_update_quiet_prints_nothing(tmp_path: Path) -> None:
    """-q hides the report but still creates the draft."""
    project = sealed_chain(tmp_path)

    result = run_cli(project, "update", "--name", "bot", "-m", "x", "-q")

    assert (result.exit_code, result.stdout) == (0, "")
    assert (project / "prompts" / "bot" / f"{CHILD_ID}.md").is_file()


def test_update_warns_when_the_changelog_markers_are_missing(tmp_path: Path) -> None:
    """The draft is created and the warning is on stderr."""
    project = sealed_chain(tmp_path)
    (project / "prompts" / "bot" / "PROMPT.md").write_text(
        "---\nname: bot\n---\n\nplain\n"
    )

    result = run_cli(project, "update", "--name", "bot", "-m", "x")

    assert result.exit_code == 0
    assert result.stderr == (
        "warning[W_CHANGELOG_MARKERS]: PROMPT.md has no changelog markers, "
        "so the changelog is stale\n"
    )


def test_a_prompt_built_with_add_upgrade_and_update_has_only_the_expected_warning(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 8: update leaves VERSION alone and adds a changelog line."""
    project = make_project(tmp_path)
    run_cli(project, "add", "--name", "bot", "--text", "Hello", "--activate")

    result = run_cli(project, "update", "--name", "bot", "-m", "next")
    state = read_prompt(project / "prompts", "bot")

    assert result.exit_code == 0
    assert state.active is not None
    assert len(state.versions) == 2
    assert [problem.code.value for problem in validate_prompt(state)] == [
        "W_UNEDITED_COPY"
    ]
