"""Tests for planning the deletion of a version."""

import pytest
from builders import FIRST, SECOND, THIRD, make_state, make_version

from promptverse.deletion import plan_delete
from promptverse.errors import PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.model import Version, version_from_document
from promptverse.plan import DeleteFile, Operation, WriteFile
from promptverse.promptdoc import PromptInfo, render_prompt_md
from promptverse.store import PromptState

FOURTH = "20251203T090000Z"
FIFTH = "20251204T090000Z"


def line() -> list[Version]:
    """Build a straight line A, B, C, all sealed."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]


def state_of(
    versions: list[Version],
    active: str | None = None,
    tags: dict[str, str] | None = None,
) -> PromptState:
    """Build a state whose PROMPT.md has a current changelog."""
    text = render_prompt_md(PromptInfo("bot", None, (), (), ()), versions)
    return make_state(*versions, active=active, tags=tags, prompt_md=text)


def deleted_files(operations: tuple[Operation, ...]) -> list[str]:
    """List the names of the files a plan deletes."""
    return [op.path.name for op in operations if isinstance(op, DeleteFile)]


def written(operations: tuple[Operation, ...]) -> dict[str, str]:
    """Map the file name of each write in a plan to its content."""
    return {op.path.name: op.content for op in operations if isinstance(op, WriteFile)}


def refusal(
    state: PromptState, target: str, *, cascade: bool = False
) -> PromptverseError:
    """Plan a deletion that must be refused and return the error."""
    with pytest.raises(PromptverseError) as caught:
        plan_delete(state, target, cascade=cascade)
    return caught.value


def test_deleting_a_middle_version_gives_its_children_its_parent() -> None:
    """The child is rewritten with the grandparent, and its seal is kept."""
    change = plan_delete(state_of(line()), SECOND, cascade=False)

    assert deleted_files(change.plan.operations) == [f"{SECOND}.md"]
    assert change.plan.notes[0] == f"parent of {THIRD}: {SECOND} -> {FIRST}"
    child = written(change.plan.operations)[f"{THIRD}.md"]
    rewritten = version_from_document(THIRD, parse_document(child, "v.md"), "v.md")
    assert (rewritten.parent, rewritten.sha256) == (FIRST, line()[2].sha256)
    assert change.summary == f"deleted {SECOND}"


def test_deleting_a_leaf_rewrites_no_other_version() -> None:
    """Nothing is below it, so only the changelog changes besides the delete."""
    change = plan_delete(state_of(line()), THIRD, cascade=False)

    assert deleted_files(change.plan.operations) == [f"{THIRD}.md"]
    assert set(written(change.plan.operations)) == {"PROMPT.md"}


def test_every_child_of_a_deleted_version_is_reparented() -> None:
    """A fork below the deleted version moves up as a whole."""
    versions = [*line(), make_version(FOURTH, SECOND, body="Four\n", sealed=True)]

    change = plan_delete(state_of(versions), SECOND, cascade=False)

    assert change.plan.notes[:2] == (
        f"parent of {THIRD}: {SECOND} -> {FIRST}",
        f"parent of {FOURTH}: {SECOND} -> {FIRST}",
    )
