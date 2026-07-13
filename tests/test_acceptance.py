"""End-to-end checks of the acceptance criteria that span several commands."""

import json
import shutil
from pathlib import Path

from builders import run_cli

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
