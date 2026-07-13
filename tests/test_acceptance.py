"""End-to-end checks of the acceptance criteria that span several commands."""

import json
import shutil
from pathlib import Path

import pytest
from builders import make_environment, run_cli
from click.testing import CliRunner

from promptverse.cli import main
from promptverse.store import read_prompt
from promptverse.validate import validate_prompt

ROOT_ID = "20251201T100000Z"
CHILD_ID = "20251201T100001Z"
DOLLAR = chr(36)
BODY = f"You are an onboarding assistant. Ask the user: {DOLLAR}{{question}}"


def succeed(project: Path, *args: str) -> str:
    """Run a command that must succeed and return its stdout."""
    result = run_cli(project, *args)
    assert result.exit_code == 0, f"{args}: {result.stderr}"
    return result.stdout


def edit_draft(project: Path, version_id: str, old: str, new: str) -> None:
    """Change the text of a draft version file, as an author would in an editor."""
    path = project / "src" / "prompts" / "user_onboarding" / f"{version_id}.md"
    path.write_text(path.read_text().replace(old, new))


def run_the_worked_example(project: Path) -> None:
    """Run the commands of section 1 of the spec, editing the drafts in between."""
    succeed(project, "init", "--dir", "src/prompts")
    succeed(
        project,
        "add",
        "--name",
        "user_onboarding",
        "--input",
        "question",
        "--text",
        BODY,
    )
    succeed(project, "upgrade", "--name", "user_onboarding")
    succeed(
        project,
        "update",
        "--name",
        "user_onboarding",
        "-m",
        "added examples",
        "--type",
        "fix",
    )
    edit_draft(project, CHILD_ID, "Ask the user:", "Ask the user, with an example:")
    succeed(project, "upgrade", "--name", "user_onboarding")


def test_the_worked_example_from_the_spec_runs_and_validates_clean(
    tmp_path: Path,
) -> None:
    """The commands of section 1 run in order and leave a valid prompt."""
    run_the_worked_example(tmp_path)

    assert succeed(tmp_path, "current", "--name", "user_onboarding") == f"{CHILD_ID}\n"
    assert succeed(tmp_path, "downgrade", "--name", "user_onboarding") == (
        f"downgrade: {CHILD_ID} -> {ROOT_ID}\n"
    )
    assert succeed(tmp_path, "validate") == "No problems found.\n"


def test_every_read_command_agrees_on_the_state_after_the_worked_example(
    tmp_path: Path,
) -> None:
    """log, heads, list and diff show the same two versions and the same active one."""
    run_the_worked_example(tmp_path)
    succeed(tmp_path, "tag", "set", "prod", "--name", "user_onboarding")

    log = succeed(tmp_path, "log", "--name", "user_onboarding")
    heads = succeed(tmp_path, "heads", "--name", "user_onboarding")
    listing = json.loads(succeed(tmp_path, "list", "--json"))
    diff = succeed(tmp_path, "diff", "--name", "user_onboarding")

    assert f"{ROOT_ID}  [initial]" in log
    assert f"{CHILD_ID}  [fix] added examples" in log
    assert "(tag: prod)" in log
    assert heads.startswith(f"{CHILD_ID}  [fix] added examples")
    assert listing[0]["active"] == CHILD_ID
    assert "+You are an onboarding assistant. Ask the user, with an example:" in diff


def test_a_finished_project_copied_elsewhere_needs_no_init(tmp_path: Path) -> None:
    """Acceptance criterion 25: a clone is a complete setup, and validate passes."""
    original = tmp_path / "original"
    original.mkdir()
    run_the_worked_example(original)
    succeed(original, "tag", "set", "prod", "--name", "user_onboarding")
    clone = tmp_path / "clone"
    shutil.copytree(original, clone)

    outputs = [
        succeed(clone, "validate"),
        succeed(clone, "list"),
        succeed(clone, "current", "--name", "user_onboarding"),
        succeed(clone, "heads", "--name", "user_onboarding"),
        succeed(clone, "log", "--name", "user_onboarding"),
        succeed(clone, "tag", "list", "--name", "user_onboarding"),
        succeed(clone, "diff", "--name", "user_onboarding"),
    ]

    assert outputs[0] == "No problems found.\n"
    assert outputs[2] == f"{CHILD_ID}\n"
    assert not (clone / "prompts.toml").samefile(original / "prompts.toml")


def test_a_cloned_project_can_still_be_changed(tmp_path: Path) -> None:
    """The same commands that read it also write it."""
    original = tmp_path / "original"
    original.mkdir()
    run_the_worked_example(original)
    clone = tmp_path / "clone"
    shutil.copytree(original, clone)

    succeed(clone, "downgrade", "--name", "user_onboarding")
    succeed(clone, "rename", "--name", "user_onboarding", "--to", "onboarding")
    state = read_prompt(clone / "src" / "prompts", "onboarding")

    assert state.active == ROOT_ID
    assert validate_prompt(state) == []
    assert (original / "src" / "prompts" / "user_onboarding").is_dir()


def test_commands_find_the_config_from_a_subdirectory(tmp_path: Path) -> None:
    """Criterion 26: dir is relative to the config file, not the current folder."""
    run_the_worked_example(tmp_path)
    deep = tmp_path / "src" / "app" / "deep"
    deep.mkdir(parents=True)

    result = run_cli(deep, "current", "--name", "user_onboarding")

    assert (result.exit_code, result.stdout) == (0, f"{CHILD_ID}\n")


def test_a_config_from_a_newer_format_is_refused_by_every_command(
    tmp_path: Path,
) -> None:
    """Criterion 26: format_version 99 stops every command with a hint to upgrade."""
    run_the_worked_example(tmp_path)
    config = tmp_path / "prompts.toml"
    config.write_text(
        config.read_text().replace("format_version = 1", "format_version = 99")
    )

    results = [
        run_cli(tmp_path, *args) for args in (["list"], ["validate"], ["tag", "list"])
    ]

    assert all(result.exit_code == 1 for result in results)
    assert all("error[E_FORMAT_TOO_NEW]" in result.stderr for result in results)
    assert all("hint: upgrade promptverse" in result.stderr for result in results)


def test_the_config_option_and_the_environment_variable_pick_a_config(
    tmp_path: Path,
) -> None:
    """--config wins over a search, and PROMPTVERSE_CONFIG does the same."""
    run_the_worked_example(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    runner = CliRunner()

    with_option = runner.invoke(
        main,
        ["list", "--config", str(tmp_path / "prompts.toml")],
        obj=make_environment(elsewhere),
    )
    env = make_environment(
        elsewhere, {"PROMPTVERSE_CONFIG": str(tmp_path / "prompts.toml")}
    )
    with_variable = runner.invoke(main, ["list"], obj=env)

    assert with_option.exit_code == with_variable.exit_code == 0
    assert "user_onboarding" in with_option.stdout
    assert with_option.stdout == with_variable.stdout


@pytest.mark.parametrize(
    "args", [["upgrade"], ["update", "-m", "x"], ["log"], ["delete"]]
)
def test_commands_that_need_a_prompt_ask_for_the_name_when_scripted(
    tmp_path: Path, args: list[str]
) -> None:
    """Acceptance criterion 22: no --name without a terminal is E_NAME_REQUIRED."""
    run_the_worked_example(tmp_path)

    result = run_cli(tmp_path, *args)

    assert result.exit_code == 1
    assert "error[E_NAME_REQUIRED]" in result.stderr
    assert "hint: prompts: user_onboarding" in result.stderr


def test_a_path_like_name_or_version_never_reaches_the_disk(tmp_path: Path) -> None:
    """Acceptance criterion 21: --name ../x and --version ../../x are rejected."""
    run_the_worked_example(tmp_path)
    before = sorted(path.name for path in tmp_path.rglob("*"))

    bad_name = run_cli(tmp_path, "log", "--name", "../x")
    bad_version = run_cli(
        tmp_path, "seal", "--name", "user_onboarding", "--version", "../../x"
    )

    assert "error[E_BAD_NAME]" in bad_name.stderr
    assert "error[E_VERSION_NOT_FOUND]" in bad_version.stderr
    assert sorted(path.name for path in tmp_path.rglob("*")) == before


def test_exit_codes_are_0_for_success_1_for_a_refusal_and_2_for_bad_usage(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 24."""
    run_the_worked_example(tmp_path)

    success = run_cli(tmp_path, "validate")
    refusal = run_cli(tmp_path, "tag", "rm", "nope", "--name", "user_onboarding")
    usage = run_cli(tmp_path, "tag", "frobnicate")

    assert (success.exit_code, refusal.exit_code, usage.exit_code) == (0, 1, 2)


def test_a_dry_run_changes_nothing_across_every_writing_command(tmp_path: Path) -> None:
    """Acceptance criterion 24: --dry-run prints a plan and writes nothing."""
    run_the_worked_example(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    name = ["--name", "user_onboarding"]

    for args in (
        ["downgrade", *name, "--dry-run"],
        ["update", *name, "-m", "x", "--dry-run"],
        ["tag", "set", "prod", *name, "--dry-run"],
        ["rename", *name, "--to", "other", "--dry-run"],
        ["delete", *name, "--version", ROOT_ID, "--dry-run"],
        ["destroy", *name, "--dry-run"],
        ["sync", *name, "--dry-run"],
        ["seal", *name, "--version", CHILD_ID, "--dry-run"],
    ):
        assert run_cli(tmp_path, *args).exit_code == 0, args

    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
