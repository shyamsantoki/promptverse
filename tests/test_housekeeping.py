"""Tests for planning rename and sync."""

from pathlib import Path

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.housekeeping import plan_rename
from promptverse.plan import RenameDir

PROMPTS = Path("/project/prompts")


def test_plan_rename_moves_only_the_directory() -> None:
    """One rename operation, and a summary line."""
    change = plan_rename(PROMPTS, "old_bot", "new_bot", new_exists=False)

    assert change.plan.operations == (
        RenameDir(PROMPTS / "old_bot", PROMPTS / "new_bot"),
    )
    assert (change.summary, change.changed) == ("renamed old_bot -> new_bot", True)


def test_plan_rename_warns_that_references_to_the_old_name_need_updating() -> None:
    """Code and config outside the project are not touched."""
    change = plan_rename(PROMPTS, "old_bot", "new_bot", new_exists=False)

    assert change.warnings == (
        "warning: code and config that refer to 'old_bot' must be updated",
    )


def test_plan_rename_refuses_a_name_that_is_taken() -> None:
    """E_PROMPT_EXISTS."""
    with pytest.raises(PromptverseError) as caught:
        plan_rename(PROMPTS, "old_bot", "taken", new_exists=True)

    assert caught.value.code is ErrorCode.PROMPT_EXISTS
    assert caught.value.message == "a prompt named 'taken' already exists"


@pytest.mark.parametrize("bad", ["", "Upper", "../x", "a/b", "has space", "x" * 65])
def test_plan_rename_refuses_an_invalid_new_name(bad: str) -> None:
    """E_BAD_NAME, before any path is built."""
    with pytest.raises(PromptverseError) as caught:
        plan_rename(PROMPTS, "old_bot", bad, new_exists=False)

    assert caught.value.code is ErrorCode.BAD_NAME


def test_plan_rename_refuses_an_invalid_old_name() -> None:
    """The name being renamed is checked too."""
    with pytest.raises(PromptverseError) as caught:
        plan_rename(PROMPTS, "../x", "ok", new_exists=False)

    assert caught.value.code is ErrorCode.BAD_NAME
