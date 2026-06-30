"""Tests for plans and their summaries."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import (
    Change,
    DeleteDir,
    DeleteFile,
    MakeDir,
    Operation,
    Plan,
    RenameDir,
    WriteFile,
    check_inside,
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
        (MakeDir(PROMPT), "create directory src/prompts/onboarding"),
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


ROOT = BASE / "src" / "prompts"


def test_check_inside_accepts_paths_below_the_prompts_directory() -> None:
    """Writes, deletes and renames inside the directory pass."""
    plan = Plan(
        operations=(
            WriteFile(ROOT / "a" / "PROMPT.md", "text", is_new=True),
            DeleteFile(ROOT / "a" / "old.md"),
            RenameDir(ROOT / "a", ROOT / "b"),
            DeleteDir(ROOT / "c"),
            MakeDir(ROOT / "d"),
        )
    )

    check_inside(plan, ROOT)


def test_check_inside_accepts_an_empty_plan() -> None:
    """A plan with no operations touches nothing."""
    check_inside(Plan(), ROOT)


@pytest.mark.parametrize(
    "operation",
    [
        WriteFile(BASE / "outside.md", "x", is_new=True),
        WriteFile(ROOT / ".." / "outside.md", "x", is_new=True),
        WriteFile(ROOT / "a" / ".." / ".." / "x", "x", is_new=True),
        WriteFile(BASE / "src" / "prompts-evil" / "x", "x", is_new=True),
        DeleteFile(Path("/etc/passwd")),
        DeleteDir(ROOT),
        DeleteDir(BASE / "src"),
        MakeDir(BASE / "elsewhere"),
        MakeDir(ROOT),
        RenameDir(ROOT / "a", BASE / "elsewhere"),
        RenameDir(BASE / "elsewhere", ROOT / "a"),
    ],
)
def test_check_inside_refuses_paths_that_escape(operation: Operation) -> None:
    """Outside paths, dot-dot parts, a same-prefix sibling and the root all fail."""
    with pytest.raises(PromptverseError) as caught:
        check_inside(Plan(operations=(operation,)), ROOT)

    assert caught.value.code is ErrorCode.PATH_ESCAPE
    assert caught.value.message.endswith(f"is not inside the prompts directory {ROOT}")


def test_check_inside_names_the_first_bad_path() -> None:
    """The error points at the offending path, not at a good one before it."""
    plan = Plan(
        operations=(
            WriteFile(ROOT / "ok.md", "x", is_new=True),
            DeleteFile(BASE / "bad.md"),
        )
    )

    with pytest.raises(PromptverseError) as caught:
        check_inside(plan, ROOT)

    assert caught.value.message.startswith(f"{BASE / 'bad.md'} is not inside")


def test_a_change_defaults_to_no_warnings() -> None:
    """Only the plan, the summary and the flag are required."""
    change = Change(Plan(), "already active", False)

    assert (change.plan, change.summary, change.changed, change.warnings) == (
        Plan(),
        "already active",
        False,
        (),
    )
