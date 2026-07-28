"""Tests for the upgrade command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    THIRD,
    bot_file,
    make_version,
    run_cli,
    setup_bot,
)

from promptverse.promptdoc import PromptInfo, PromptInput
from promptverse.template import TEMPLATE_BODY

SEALED_NOW = "20251201T100000Z"
DOLLAR = chr(36)


def test_upgrade_seals_the_first_draft_and_activates_it(tmp_path: Path) -> None:
    """The root becomes active and sealed, and the summary says so."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"upgrade: none -> {FIRST} (sealed)\n"
    assert bot_file(project, "VERSION") == f"{FIRST}\n"
    assert f"sealed_at: {SEALED_NOW}\n" in bot_file(project, f"{FIRST}.md")
    assert "sha256: " in bot_file(project, f"{FIRST}.md")


def test_upgrade_goes_to_the_head_by_default_and_seals_it(tmp_path: Path) -> None:
    """A draft child at the end of a line becomes active."""
    project = setup_bot(
        tmp_path,
        [
            make_version(FIRST, None, sealed=True),
            make_version(SECOND, FIRST, body="New\n"),
        ],
        active=FIRST,
    )

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.stdout == f"upgrade: {FIRST} -> {SECOND} (sealed)\n"
    assert bot_file(project, "VERSION") == f"{SECOND}\n"


def test_upgrade_at_the_head_says_so_and_changes_nothing(tmp_path: Path) -> None:
    """Exit 0, no writes."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, sealed=True)], active=FIRST
    )
    before = bot_file(project, "VERSION")

    result = run_cli(project, "upgrade", "--name", "bot")

    assert (result.exit_code, result.stdout) == (0, "already at head\n")
    assert bot_file(project, "VERSION") == before


def test_upgrade_plus_one_and_an_explicit_target_work(tmp_path: Path) -> None:
    """+N and an ID prefix are both accepted as TARGET."""
    versions = [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    step = run_cli(project, "upgrade", "+1", "--name", "bot")
    jump = run_cli(project, "upgrade", "20251202", "--name", "bot")

    assert step.stdout == f"upgrade: {FIRST} -> {SECOND}\n"
    assert jump.stdout == f"upgrade: {SECOND} -> {THIRD}\n"


def test_upgrade_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """The summary and the files that would change."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])
    before = bot_file(project, f"{FIRST}.md")

    result = run_cli(project, "upgrade", "--name", "bot", "--dry-run")

    assert result.stdout == (
        f"(dry run) upgrade: none -> {FIRST} (sealed)\n"
        "Planned changes:\n"
        f"  change prompts/bot/{FIRST}.md\n"
        "  change prompts/bot/VERSION\n"
    )
    assert bot_file(project, f"{FIRST}.md") == before
    assert bot_file(project, "VERSION") == ""


def test_upgrade_quiet_prints_nothing_but_still_activates(tmp_path: Path) -> None:
    """-q hides the summary line."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", "--name", "bot", "-q")

    assert (result.exit_code, result.stdout) == (0, "")
    assert bot_file(project, "VERSION") == f"{FIRST}\n"


def test_upgrade_with_two_reachable_heads_lists_them(tmp_path: Path) -> None:
    """E_MULTIPLE_HEADS shows each candidate, and nothing changes."""
    versions = [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, FIRST, body="Three\n", sealed=True),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.exit_code == 1
    assert result.stdout == ""
    assert (
        "error[E_MULTIPLE_HEADS]: 2 heads can be reached, so 'head' is ambiguous"
        in result.stderr
    )
    assert f"hint: {SECOND} [fix] a change" in result.stderr
    assert f"hint: {THIRD} [fix] a change" in result.stderr
    assert bot_file(project, "VERSION") == f"{FIRST}\n"


def test_upgrade_plus_one_at_a_fork_is_refused(tmp_path: Path) -> None:
    """E_MULTIPLE_CHILDREN."""
    versions = [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, FIRST, body="Three\n", sealed=True),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    result = run_cli(project, "upgrade", "+1", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_MULTIPLE_CHILDREN]" in result.stderr


def test_upgrade_to_an_older_version_names_the_downgrade_command(
    tmp_path: Path,
) -> None:
    """E_WRONG_DIRECTION, with the command to use."""
    versions = [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
    ]
    project = setup_bot(tmp_path, versions, active=SECOND)

    result = run_cli(project, "upgrade", FIRST, "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_WRONG_DIRECTION]" in result.stderr
    assert f"hint: use: prompt downgrade {FIRST}" in result.stderr


def test_upgrade_refuses_a_draft_that_still_holds_the_template(tmp_path: Path) -> None:
    """E_UNEDITED_TEMPLATE, and the draft stays a draft."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body=TEMPLATE_BODY)])

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.exit_code == 1
    assert (
        f"error[E_UNEDITED_TEMPLATE]: {FIRST} still holds the template text"
        in result.stderr
    )
    assert bot_file(project, "VERSION") == ""
    assert "sha256" not in bot_file(project, f"{FIRST}.md")


def test_upgrade_needs_force_for_an_unedited_copy_of_the_parent(tmp_path: Path) -> None:
    """E_UNEDITED_COPY, then success with --force."""
    versions = [
        make_version(FIRST, None, body="Same\n", sealed=True),
        make_version(SECOND, FIRST, body="Same\n"),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    refused = run_cli(project, "upgrade", "--name", "bot")
    forced = run_cli(project, "upgrade", "--name", "bot", "--force")

    assert "error[E_UNEDITED_COPY]" in refused.stderr
    assert forced.stdout == f"upgrade: {FIRST} -> {SECOND} (sealed)\n"


def test_upgrade_refuses_a_sealed_version_edited_by_hand(tmp_path: Path) -> None:
    """E_SEAL_MISMATCH points at update and at seal --force."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, body="Hello\n", sealed=True)]
    )
    path = project / "prompts" / "bot" / f"{FIRST}.md"
    path.write_text(path.read_text().replace("Hello", "Hacked"))

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.exit_code == 1
    assert (
        f"error[E_SEAL_MISMATCH]: {FIRST} was edited after it was sealed"
        in result.stderr
    )
    assert "hint: or repair the seal with: prompt seal --force" in result.stderr


def test_upgrade_warns_about_placeholders_missing_from_the_inputs(
    tmp_path: Path,
) -> None:
    """The warning goes to stderr and the move still happens."""
    body = f"Ask {DOLLAR}{{question}} in a {DOLLAR}{{tone}} tone\n"
    info = PromptInfo(None, None, (PromptInput("question"),), (), ())
    project = setup_bot(tmp_path, [make_version(FIRST, None, body=body)], info=info)

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.exit_code == 0
    assert result.stdout == f"upgrade: none -> {FIRST} (sealed)\n"
    assert result.stderr == (
        "warning[W_UNDECLARED_INPUT]: the body uses the placeholder 'tone', "
        "which is not listed under inputs\n"
    )


def test_upgrade_refuses_a_prompt_with_a_broken_version_file(tmp_path: Path) -> None:
    """A load problem stops the command before anything is planned."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])
    (project / "prompts" / "bot" / f"{SECOND}.md").write_text("no front matter")

    result = run_cli(project, "upgrade", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_FRONTMATTER]" in result.stderr
    assert bot_file(project, "VERSION") == ""


def test_upgrade_needs_a_name_when_not_interactive(tmp_path: Path) -> None:
    """Even with one prompt, a script must say which."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade")

    assert result.exit_code == 1
    assert "error[E_NAME_REQUIRED]" in result.stderr
    assert "hint: prompts: bot" in result.stderr


def test_upgrade_uses_the_only_prompt_on_a_terminal(tmp_path: Path) -> None:
    """The choice is announced on stderr."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", interactive=True)

    assert result.exit_code == 0
    assert result.stderr == "Using prompt 'bot'\n"
    assert result.stdout == f"upgrade: none -> {FIRST} (sealed)\n"


def test_upgrade_reports_a_prompt_that_does_not_exist(tmp_path: Path) -> None:
    """E_PROMPT_NOT_FOUND lists the existing prompts."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", "--name", "other")

    assert result.exit_code == 1
    assert "error[E_PROMPT_NOT_FOUND]: no prompt named 'other'" in result.stderr
    assert "hint: existing prompts: bot" in result.stderr


def test_a_mistyped_flag_is_an_unknown_option_with_a_suggestion(
    tmp_path: Path,
) -> None:
    """--dryrun is not read as a version, and the usage error names --dry-run."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", "--name", "bot", "--dryrun")

    assert result.exit_code == 2
    assert "No such option" in result.stderr
    assert "--dryrun" in result.stderr
    assert "--dry-run" in result.stderr
    assert bot_file(project, "VERSION") == ""


def test_a_dashed_argument_that_is_not_a_step_is_an_unknown_option(
    tmp_path: Path,
) -> None:
    """Only -N is a target, so -x is refused as an option."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "downgrade", "--name", "bot", "-x")

    assert result.exit_code == 2
    assert "No such option" in result.stderr


def test_a_step_such_as_minus_one_is_still_a_target(tmp_path: Path) -> None:
    """The dash that made unknown options pass is kept for -N."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, sealed=True)], active=FIRST
    )

    result = run_cli(project, "downgrade", "--name", "bot", "-1")

    assert "error[E_AT_ROOT]" in result.stderr
