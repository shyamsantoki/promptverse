"""Tests for the plans built by the authoring commands."""

from pathlib import Path

import pytest

from promptverse.authoring import plan_init
from promptverse.config import render_config
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import MakeDir, Plan, WriteFile

ROOT = Path("/project")


def init_plan(directory: str = "prompts", **facts: bool) -> Plan:
    """Plan an init with all the existence facts false unless given."""
    options = {"config_exists": False, "dir_exists": False, "force": False, **facts}
    return plan_init(ROOT, directory, **options)


def test_plan_init_writes_the_config_and_makes_the_directory() -> None:
    """A fresh project gets both, with the config first."""
    assert init_plan("src/prompts").operations == (
        WriteFile(ROOT / "prompts.toml", render_config("src/prompts"), is_new=True),
        MakeDir(ROOT / "src" / "prompts"),
    )


def test_plan_init_leaves_an_existing_directory_alone() -> None:
    """No MakeDir when the folder is already there."""
    assert init_plan(dir_exists=True).operations == (
        WriteFile(ROOT / "prompts.toml", render_config("prompts"), is_new=True),
    )


def test_plan_init_overwrites_an_existing_config_only_with_force() -> None:
    """With force the write is a change, not a creation."""
    operations = init_plan(config_exists=True, force=True).operations

    assert operations[0] == WriteFile(
        ROOT / "prompts.toml", render_config("prompts"), is_new=False
    )


def test_plan_init_refuses_to_overwrite_a_config_without_force() -> None:
    """E_CONFIG_EXISTS with a hint about --force."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(config_exists=True)

    assert caught.value.code is ErrorCode.CONFIG_EXISTS
    assert caught.value.message == "prompts.toml already exists in /project"
    assert caught.value.hints == ("use --force to overwrite it",)


@pytest.mark.parametrize(
    ("typed", "written"),
    [
        ("./prompts/", "prompts"),
        ("a//b", "a/b"),
        ("a/../b", "b"),
        ("src/./prompts", "src/prompts"),
    ],
)
def test_plan_init_writes_the_directory_in_a_normal_form(
    typed: str, written: str
) -> None:
    """Dots and doubled slashes are folded away before the config is written."""
    first = init_plan(typed).operations[0]

    assert isinstance(first, WriteFile)
    assert first.content == render_config(written)


@pytest.mark.parametrize(
    "directory", ["..", "../x", "a/../../x", "/etc", "/project/prompts"]
)
def test_plan_init_rejects_a_directory_outside_the_project(directory: str) -> None:
    """Climbing out of the project, or an absolute path, is refused."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(directory)

    assert caught.value.code is ErrorCode.DIR_OUTSIDE_PROJECT
    assert caught.value.message == f"init: dir '{directory}' is outside the project"


@pytest.mark.parametrize("directory", [".", "./", "a/..", ""])
def test_plan_init_rejects_the_project_root_as_the_prompts_directory(
    directory: str,
) -> None:
    """Prompts must not share a folder with the project's own files."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(directory)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message.endswith("not the root")
