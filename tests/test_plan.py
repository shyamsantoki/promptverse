"""Tests for plans and their summaries."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from promptverse.plan import (
    DeleteDir,
    DeleteFile,
    Operation,
    Plan,
    RenameDir,
    WriteFile,
    describe_operation,
    render_plan,
    show_path,
)

BASE = Path("/project")
PROMPT = BASE / "src" / "prompts" / "onboarding"


def test_show_path_is_relative_to_the_base_with_forward_slashes() -> None:
    """Paths inside the project are shown from the project root."""
    assert show_path(PROMPT / "PROMPT.md", BASE) == "src/prompts/onboarding/PROMPT.md"


def test_show_path_keeps_a_path_outside_the_base_whole() -> None:
    """A path that is not under the base is shown as it is."""
    assert show_path(Path("/elsewhere/x"), BASE) == "/elsewhere/x"


@pytest.mark.parametrize(
    ("operation", "line"),
    [
        (
            WriteFile(PROMPT / "a.md", "text", is_new=True),
            "create src/prompts/onboarding/a.md",
        ),
        (
            WriteFile(PROMPT / "a.md", "text", is_new=False),
            "change src/prompts/onboarding/a.md",
        ),
        (DeleteFile(PROMPT / "a.md"), "delete src/prompts/onboarding/a.md"),
        (
            RenameDir(BASE / "src" / "old", BASE / "src" / "new"),
            "rename src/old -> src/new",
        ),
        (DeleteDir(PROMPT), "delete directory src/prompts/onboarding"),
    ],
)
def test_describe_operation_says_what_will_happen(
    operation: Operation, line: str
) -> None:
    """Each kind of operation has its own wording."""
    assert describe_operation(operation, BASE) == line


def test_operations_are_immutable() -> None:
    """A plan cannot be altered after it is built."""
    operation = DeleteFile(PROMPT / "a.md")

    with pytest.raises(FrozenInstanceError):
        operation.path = PROMPT / "b.md"  # type: ignore[misc]


def test_render_plan_lists_operations_in_order_then_the_notes() -> None:
    """The summary shows what will be written, then the extra effects."""
    plan = Plan(
        operations=(
            WriteFile(PROMPT / "PROMPT.md", "text", is_new=True),
            WriteFile(PROMPT / "VERSION", "id\n", is_new=False),
        ),
        notes=("VERSION: none -> 20251130T190234Z",),
    )

    assert render_plan(plan, BASE) == (
        "Planned changes:\n"
        "  create src/prompts/onboarding/PROMPT.md\n"
        "  change src/prompts/onboarding/VERSION\n"
        "  VERSION: none -> 20251130T190234Z"
    )


def test_render_plan_shows_notes_when_there_are_no_operations() -> None:
    """A plan with only notes still has something to say."""
    assert render_plan(Plan(notes=("nothing to write",)), BASE) == (
        "Planned changes:\n  nothing to write"
    )


def test_render_plan_says_no_changes_for_an_empty_plan() -> None:
    """A plan that does nothing is reported plainly."""
    assert render_plan(Plan(), BASE) == "No changes."


def test_a_default_plan_is_empty() -> None:
    """Both parts default to empty tuples."""
    assert (Plan().operations, Plan().notes) == ((), ())
