"""Tests for the tag commands."""

import json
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


def test_tag_set_refuses_reserved_and_invalid_names(tmp_path: Path) -> None:
    """E_TAGS_FORMAT, and nothing is written."""
    project = chain(tmp_path)

    reserved = run_cli(project, "tag", "set", "head", "--name", "bot")
    invalid = run_cli(project, "tag", "set", "Prod", "--name", "bot")

    assert (
        "error[E_TAGS_FORMAT]: 'head' is reserved and cannot be used as a tag"
        in reserved.stderr
    )
    assert "error[E_TAGS_FORMAT]: 'Prod' is not a valid tag name" in invalid.stderr
    assert not tags_path(project).exists()


def test_tag_set_with_nothing_active_needs_a_version(tmp_path: Path) -> None:
    """E_NO_ACTIVE, with the flag to pass."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, sealed=True)])

    result = run_cli(project, "tag", "set", "prod", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_NO_ACTIVE]" in result.stderr
    assert "hint: pass --version TARGET" in result.stderr


def test_tag_set_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """Only TAGS would change."""
    project = chain(tmp_path)

    result = run_cli(project, "tag", "set", "prod", "--name", "bot", "--dry-run")

    assert result.stdout == (
        f"(dry run) tagged prod: {SECOND}\n"
        "Planned changes:\n"
        "  create prompts/bot/TAGS\n"
    )
    assert not tags_path(project).exists()


def test_tag_set_quiet_prints_nothing(tmp_path: Path) -> None:
    """-q hides the report."""
    project = chain(tmp_path)

    result = run_cli(project, "tag", "set", "prod", "--name", "bot", "-q")

    assert (result.exit_code, result.stdout) == (0, "")
    assert tags_path(project).exists()


def test_tag_rm_removes_a_tag_and_keeps_the_others(tmp_path: Path) -> None:
    """The file is rewritten without it."""
    project = chain(tmp_path, tags={"prod": SECOND, "qa": FIRST})

    result = run_cli(project, "tag", "rm", "prod", "--name", "bot")

    assert result.stdout == f"removed tag prod (was {SECOND})\n"
    assert bot_file(project, "TAGS") == f"qa {FIRST}\n"


def test_tag_rm_of_the_last_tag_deletes_the_file(tmp_path: Path) -> None:
    """No empty TAGS file is left."""
    project = chain(tmp_path, tags={"prod": SECOND})

    run_cli(project, "tag", "rm", "prod", "--name", "bot")

    assert not tags_path(project).exists()


def test_tag_rm_of_an_unknown_tag_is_an_error(tmp_path: Path) -> None:
    """E_TAG_NOT_FOUND lists the tags there are."""
    project = chain(tmp_path, tags={"prod": SECOND})

    result = run_cli(project, "tag", "rm", "nope", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_TAG_NOT_FOUND]: no tag named 'nope'" in result.stderr
    assert "hint: tags: prod" in result.stderr


def test_tag_list_shows_each_tag_with_its_version(tmp_path: Path) -> None:
    """Sorted by tag, with type and message."""
    project = chain(tmp_path, tags={"qa": FIRST, "prod": SECOND})

    result = run_cli(project, "tag", "list", "--name", "bot")

    assert result.stdout == (
        f"prod  {SECOND}  [fix] a change\nqa    {FIRST}  [initial] a change\n"
    )


def test_tag_list_json_is_an_array_of_tag_and_version(tmp_path: Path) -> None:
    """The shape from the spec."""
    project = chain(tmp_path, tags={"qa": FIRST, "prod": SECOND})

    result = run_cli(project, "tag", "list", "--name", "bot", "--json")

    assert json.loads(result.stdout) == [
        {"tag": "prod", "version": SECOND},
        {"tag": "qa", "version": FIRST},
    ]


def test_tag_list_says_so_when_there_are_no_tags(tmp_path: Path) -> None:
    """Exit 0 with a plain line."""
    result = run_cli(chain(tmp_path), "tag", "list", "--name", "bot")

    assert (result.exit_code, result.stdout) == (0, "No tags.\n")


def test_a_tag_works_as_a_target_in_other_commands(tmp_path: Path) -> None:
    """Acceptance criterion 15: a tag resolves wherever a version is expected."""
    project = chain(tmp_path, tags={"stable": FIRST})

    result = run_cli(project, "downgrade", "stable", "--name", "bot")

    assert result.stdout == f"downgrade: {SECOND} -> {FIRST}\n"


def test_a_malformed_tags_file_stops_a_tag_change(tmp_path: Path) -> None:
    """The prompt must load cleanly before it is changed."""
    project = chain(tmp_path)
    tags_path(project).write_text("not a valid line\n")

    result = run_cli(project, "tag", "set", "prod", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_TAGS_FORMAT]" in result.stderr
    assert tags_path(project).read_text() == "not a valid line\n"
