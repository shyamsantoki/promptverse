"""Tests for applying plans to the filesystem."""

from pathlib import Path

from promptverse.apply import apply_plan
from promptverse.plan import Plan, WriteFile


class CountingToken:
    """A token source that returns 0001, 0002 and so on, so names are predictable."""

    def __init__(self) -> None:
        """Start counting at zero."""
        self.count = 0

    def __call__(self) -> str:
        """Return the next token.

        Returns:
            A four digit counter.
        """
        self.count += 1
        return f"{self.count:04d}"


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Map every path under a folder to its bytes, or None for a directory."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def leftovers(root: Path) -> list[str]:
    """List any temporary or backup entries under a folder."""
    return [p.name for p in root.rglob("*") if p.name.startswith(".promptverse-")]


def test_apply_plan_does_nothing_for_an_empty_plan(tmp_path: Path) -> None:
    """No operations means no changes."""
    apply_plan(Plan(), tmp_path)

    assert snapshot(tmp_path) == {}


def test_apply_plan_creates_a_file_and_any_missing_parent_directories(
    tmp_path: Path,
) -> None:
    """A new prompt directory appears together with its files."""
    target = tmp_path / "onboarding" / "PROMPT.md"

    apply_plan(Plan(operations=(WriteFile(target, "text\n", is_new=True),)), tmp_path)

    assert snapshot(tmp_path) == {"onboarding": None, "onboarding/PROMPT.md": b"text\n"}


def test_apply_plan_replaces_a_file_and_leaves_no_backup(tmp_path: Path) -> None:
    """The old content is gone and nothing temporary stays behind."""
    (tmp_path / "VERSION").write_text("old\n")

    apply_plan(
        Plan(operations=(WriteFile(tmp_path / "VERSION", "new\n", is_new=False),)),
        tmp_path,
    )

    assert snapshot(tmp_path) == {"VERSION": b"new\n"}
