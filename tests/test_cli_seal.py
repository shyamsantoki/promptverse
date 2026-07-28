"""Tests for the seal command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    bot_file,
    make_version,
    run_cli,
    setup_bot,
)

from promptverse.template import TEMPLATE_BODY

SEALED_NOW = "20251201T100000Z"


def test_seal_locks_a_draft_without_activating_it(tmp_path: Path) -> None:
    """The version file gets its hash and time, and VERSION stays empty."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"seal: {FIRST} (sealed)\n"
    assert f"sealed_at: {SEALED_NOW}\n" in bot_file(project, f"{FIRST}.md")
    assert bot_file(project, "VERSION") == ""


def test_seal_accepts_a_prefix_a_file_name_and_a_tag(tmp_path: Path) -> None:
    """Any plain target works."""
    versions = [
        make_version(FIRST, None, body="One\n"),
        make_version(SECOND, FIRST, body="Two\n"),
    ]
    project = setup_bot(tmp_path, versions, tags={"next": SECOND})

    by_prefix = run_cli(project, "seal", "--version", "20251130", "--name", "bot")
    by_name = run_cli(project, "seal", "--version", f"{FIRST}.md", "--name", "bot")
    by_tag = run_cli(project, "seal", "--version", "next", "--name", "bot")

    assert by_prefix.stdout == f"seal: {FIRST} (sealed)\n"
    assert by_name.stdout == f"seal: {FIRST} is already sealed\n"
    assert by_tag.stdout == f"seal: {SECOND} (sealed)\n"


def test_sealing_a_sealed_version_changes_nothing(tmp_path: Path) -> None:
    """Exit 0 and no writes."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, sealed=True)])
    before = bot_file(project, f"{FIRST}.md")

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot")

    assert (result.exit_code, result.stdout) == (
        0,
        f"seal: {FIRST} is already sealed\n",
    )
    assert bot_file(project, f"{FIRST}.md") == before


def test_seal_refuses_an_edited_seal_and_force_repairs_it(tmp_path: Path) -> None:
    """Acceptance criterion 10: seal --force repairs a hand edit."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, body="Hello\n", sealed=True)]
    )
    path = project / "prompts" / "bot" / f"{FIRST}.md"
    path.write_text(path.read_text().replace("Hello", "Hacked"))

    refused = run_cli(project, "seal", "--version", FIRST, "--name", "bot")
    repaired = run_cli(project, "seal", "--version", FIRST, "--name", "bot", "--force")
    check = run_cli(project, "seal", "--version", FIRST, "--name", "bot")

    assert refused.exit_code == 1
    assert (
        f"error[E_SEAL_MISMATCH]: {FIRST} was edited after it was sealed"
        in refused.stderr
    )
    assert repaired.stdout == f"seal: {FIRST} (re-sealed)\n"
    assert check.stdout == f"seal: {FIRST} is already sealed\n"


def test_repairing_the_active_version_warns_on_stderr(tmp_path: Path) -> None:
    """The live prompt changed, so the user is told."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, body="Hello\n", sealed=True)], active=FIRST
    )
    path = project / "prompts" / "bot" / f"{FIRST}.md"
    path.write_text(path.read_text().replace("Hello", "Hacked"))

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot", "--force")

    assert result.exit_code == 0
    assert result.stderr == (
        "warning: the active version was changed, so the live prompt is different now\n"
    )


def test_seal_refuses_a_template_draft_even_with_force(tmp_path: Path) -> None:
    """--force only bypasses the unedited-copy check."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body=TEMPLATE_BODY)])

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot", "--force")

    assert result.exit_code == 1
    assert "error[E_UNEDITED_TEMPLATE]" in result.stderr
    assert "sha256" not in bot_file(project, f"{FIRST}.md")


def test_seal_needs_the_version_option_when_it_cannot_ask(tmp_path: Path) -> None:
    """E_MISSING_OPTION names the flag."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "seal", "--name", "bot")

    assert result.exit_code == 1
    assert result.stderr == (
        "error[E_MISSING_OPTION]: missing required option --version\n"
        "  hint: pass --version VALUE\n"
    )


def test_seal_asks_for_the_version_on_a_terminal(tmp_path: Path) -> None:
    """With a terminal the missing value is asked for."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(
        project, "seal", "--name", "bot", interactive=True, answers=f"{FIRST}\n"
    )

    assert result.exit_code == 0
    assert result.stdout == f"Version: {FIRST}\nseal: {FIRST} (sealed)\n"


def test_seal_reports_an_unknown_version(tmp_path: Path) -> None:
    """E_VERSION_NOT_FOUND."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "seal", "--version", "nothing", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_VERSION_NOT_FOUND]: no version matches 'nothing'" in result.stderr


def test_seal_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """Only the version file would change."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])
    before = bot_file(project, f"{FIRST}.md")

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot", "--dry-run")

    assert result.stdout == (
        f"(dry run) seal: {FIRST} (sealed)\n"
        "Planned changes:\n"
        f"  change prompts/bot/{FIRST}.md\n"
    )
    assert bot_file(project, f"{FIRST}.md") == before
