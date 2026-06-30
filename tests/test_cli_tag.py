"""Tests for the tag commands."""

from pathlib import Path

from builders import FIRST, SECOND, bot_file, make_version, run_cli, setup_bot


def chain(tmp_path: Path, *, tags: dict[str, str] | None = None) -> Path:
    """Create two sealed versions with the second active."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
    ]
    return setup_bot(tmp_path, versions, active=SECOND, tags=tags)


def tags_path(project: Path) -> Path:
    """Return the path of the TAGS file of the bot prompt."""
    return project / "prompts" / "bot" / "TAGS"


def test_tag_set_points_a_new_tag_at_the_active_version(tmp_path: Path) -> None:
    """The file is created with one line."""
    project = chain(tmp_path)

    result = run_cli(project, "tag", "set", "prod", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"tagged prod: {SECOND}\n"
    assert bot_file(project, "TAGS") == f"prod {SECOND}\n"


def test_tag_set_moves_an_existing_tag_and_says_where_from(tmp_path: Path) -> None:
    """The report shows the old and the new target."""
    project = chain(tmp_path, tags={"prod": FIRST})

    result = run_cli(project, "tag", "set", "prod", "--name", "bot")

    assert result.stdout == f"moved prod: {FIRST} -> {SECOND}\n"
    assert bot_file(project, "TAGS") == f"prod {SECOND}\n"


def test_tag_set_takes_an_explicit_version(tmp_path: Path) -> None:
    """--version can be an ID or a prefix."""
    project = chain(tmp_path)

    result = run_cli(
        project, "tag", "set", "old", "--version", "20251130", "--name", "bot"
    )

    assert result.stdout == f"tagged old: {FIRST}\n"


def test_tag_set_for_a_tag_already_in_place_changes_nothing(tmp_path: Path) -> None:
    """Exit 0 and no write."""
    project = chain(tmp_path, tags={"prod": SECOND})
    before = bot_file(project, "TAGS")

    result = run_cli(project, "tag", "set", "prod", "--name", "bot")

    assert (result.exit_code, result.stdout) == (
        0,
        f"prod already points at {SECOND}\n",
    )
    assert bot_file(project, "TAGS") == before
