"""Tests for planning rename and sync."""

from pathlib import Path

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.changelog import render_changelog
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.housekeeping import plan_rename, plan_sync
from promptverse.model import Version
from promptverse.plan import RenameDir, WriteFile
from promptverse.promptdoc import PromptInfo, render_prompt_md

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


def versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
    ]


def stale_prompt_md() -> str:
    """Build a PROMPT.md whose changelog only lists the root."""
    return render_prompt_md(PromptInfo("bot", None, (), (), ()), versions()[:1])


def test_plan_sync_rewrites_a_stale_changelog() -> None:
    """The region gets every version, and the rest of the file is kept."""
    state = make_state(*versions(), prompt_md=stale_prompt_md())

    change = plan_sync(state)

    assert (change.summary, change.changed) == ("changelog updated", True)
    (operation,) = change.plan.operations
    assert isinstance(operation, WriteFile)
    assert operation.path.name == "PROMPT.md"
    assert operation.content.startswith("---\nname: bot\n---\n\n")
    assert render_changelog(versions()) in operation.content


def test_plan_sync_reports_a_current_changelog_as_up_to_date() -> None:
    """Nothing to write."""
    text = render_prompt_md(PromptInfo("bot", None, (), (), ()), versions())

    change = plan_sync(make_state(*versions(), prompt_md=text))

    assert (change.summary, change.changed, change.plan.operations) == (
        "changelog up to date",
        False,
        (),
    )


def test_plan_sync_does_not_rewrite_a_file_that_only_differs_in_line_endings() -> None:
    """CRLF alone is not stale."""
    text = render_prompt_md(PromptInfo("bot", None, (), (), ()), versions()).replace(
        "\n", "\r\n"
    )

    assert plan_sync(make_state(*versions(), prompt_md=text)).changed is False


def test_plan_sync_warns_and_changes_nothing_when_the_markers_are_missing() -> None:
    """The markers are never inserted into an existing file."""
    state = make_state(*versions(), prompt_md="---\nname: bot\n---\n\nplain text\n")

    change = plan_sync(state)

    assert (change.summary, change.changed, change.plan.operations) == (
        "no changelog to update",
        False,
        (),
    )
    assert change.warnings == (
        "warning[W_CHANGELOG_MARKERS]: PROMPT.md has no changelog markers, "
        "so nothing was updated",
    )


def test_plan_sync_needs_a_prompt_md() -> None:
    """E_PROMPT_MD_MISSING."""
    with pytest.raises(PromptverseError) as caught:
        plan_sync(make_state(*versions()))

    assert caught.value.code is ErrorCode.PROMPT_MD_MISSING


def test_plan_sync_reports_broken_front_matter() -> None:
    """The error of the changelog code comes through."""
    with pytest.raises(PromptverseError) as caught:
        plan_sync(make_state(*versions(), prompt_md="no front matter"))

    assert caught.value.code is ErrorCode.FRONTMATTER
