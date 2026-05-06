"""Tests for plans and their summaries."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from promptverse.plan import (
    DeleteDir,
    DeleteFile,
    Operation,
    RenameDir,
    WriteFile,
    describe_operation,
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
