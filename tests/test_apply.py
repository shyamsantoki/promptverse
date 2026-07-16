"""Tests for applying plans to the filesystem."""

import logging
from collections.abc import Collection
from pathlib import Path

import pytest

from promptverse import apply as apply_module
from promptverse.apply import apply_plan, default_rename
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import DeleteDir, DeleteFile, MakeDir, Plan, RenameDir, WriteFile
from promptverse.store import TEMP_PREFIX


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


def test_apply_plan_writes_utf8_and_does_not_translate_newlines(tmp_path: Path) -> None:
    """Text goes to disk as UTF-8, with the newlines it was given."""
    operation = WriteFile(tmp_path / "x.md", "café\nline\n", is_new=True)

    apply_plan(Plan(operations=(operation,)), tmp_path)

    assert (tmp_path / "x.md").read_bytes() == "café\nline\n".encode()


def build_tree(root: Path) -> None:
    """Create the files and directories the mixed plan works on."""
    (root / "a.md").write_text("old a")
    (root / "b.md").write_text("old b")
    (root / "d").mkdir()
    (root / "d" / "inner.md").write_text("inner")
    (root / "f").mkdir()
    (root / "f" / "gone.md").write_text("gone")


def mixed_plan(root: Path) -> Plan:
    """Build a plan that replaces, deletes, creates and renames, using six renames."""
    return Plan(
        operations=(
            WriteFile(root / "a.md", "new a", is_new=False),
            DeleteFile(root / "b.md"),
            WriteFile(root / "c.md", "new c", is_new=True),
            RenameDir(root / "d", root / "e"),
            DeleteDir(root / "f"),
        )
    )


def test_apply_plan_runs_a_mixed_plan_to_the_end(tmp_path: Path) -> None:
    """Replace, delete, create, rename and delete directory all take effect."""
    build_tree(tmp_path)

    apply_plan(mixed_plan(tmp_path), tmp_path, token=CountingToken())

    assert snapshot(tmp_path) == {
        "a.md": b"new a",
        "c.md": b"new c",
        "e": None,
        "e/inner.md": b"inner",
    }


class FailingRename:
    """A rename function that fails on chosen calls and works on all others."""

    def __init__(self, fail_at: Collection[int], error: BaseException) -> None:
        """Remember which calls fail and with what.

        Args:
            fail_at: The 1-based call numbers that fail.
            error: What to raise on those calls.
        """
        self.fail_at = set(fail_at)
        self.error = error
        self.calls = 0

    def __call__(self, source: Path, target: Path) -> None:
        """Count the call, then fail or move the path.

        Args:
            source: What to move.
            target: Where to move it.
        """
        self.calls += 1
        if self.calls in self.fail_at:
            raise self.error
        default_rename(source, target)


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4, 5, 6])
def test_apply_plan_restores_everything_when_any_single_rename_fails(
    tmp_path: Path, fail_at: int
) -> None:
    """Failing at any step leaves the tree as it was, with no temp or backup files."""
    build_tree(tmp_path)
    before = snapshot(tmp_path)

    with pytest.raises(PromptverseError) as caught:
        apply_plan(
            mixed_plan(tmp_path),
            tmp_path,
            rename=FailingRename({fail_at}, OSError("boom")),
            token=CountingToken(),
        )

    assert caught.value.code is ErrorCode.WRITE_FAILED
    assert caught.value.message == "could not apply the changes: boom"
    assert caught.value.hints == ("nothing was changed",)
    assert snapshot(tmp_path) == before
    assert leftovers(tmp_path) == []


def test_apply_plan_restores_everything_on_an_interrupt(tmp_path: Path) -> None:
    """Ctrl-C part way through rolls back and is not swallowed."""
    build_tree(tmp_path)
    before = snapshot(tmp_path)

    with pytest.raises(KeyboardInterrupt):
        apply_plan(
            mixed_plan(tmp_path),
            tmp_path,
            rename=FailingRename({4}, KeyboardInterrupt()),
            token=CountingToken(),
        )

    assert snapshot(tmp_path) == before


def test_apply_plan_touches_no_original_when_a_temp_file_cannot_be_written(
    tmp_path: Path,
) -> None:
    """Writing a temp file under a regular file fails during staging."""
    (tmp_path / "blocker").write_text("not a directory")
    (tmp_path / "keep.md").write_text("keep")
    before = snapshot(tmp_path)
    plan = Plan(
        operations=(
            WriteFile(tmp_path / "keep.md", "changed", is_new=False),
            WriteFile(tmp_path / "blocker" / "x.md", "x", is_new=True),
        )
    )

    with pytest.raises(PromptverseError) as caught:
        apply_plan(plan, tmp_path, token=CountingToken())

    assert caught.value.code is ErrorCode.WRITE_FAILED
    assert snapshot(tmp_path) == before


def test_apply_plan_says_where_the_originals_are_when_restoring_also_fails(
    tmp_path: Path,
) -> None:
    """If the undo fails too, the error points at the backup with the original."""
    (tmp_path / "VERSION").write_text("old\n")
    plan = Plan(operations=(WriteFile(tmp_path / "VERSION", "new\n", is_new=False),))

    with pytest.raises(PromptverseError) as caught:
        apply_plan(
            plan,
            tmp_path,
            rename=FailingRename({2, 3}, OSError("boom")),
            token=CountingToken(),
        )

    assert caught.value.hints[0].startswith("restoring failed: ")
    assert caught.value.hints[1] == "files named .promptverse-bak-* hold the originals"
    assert (tmp_path / ".promptverse-bak-0002").read_text() == "old\n"


def test_apply_plan_refuses_to_rename_onto_an_existing_directory(
    tmp_path: Path,
) -> None:
    """A rename never replaces a directory, and the failure is rolled back."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    before = snapshot(tmp_path)

    with pytest.raises(PromptverseError) as caught:
        apply_plan(
            Plan(operations=(RenameDir(tmp_path / "a", tmp_path / "b"),)), tmp_path
        )

    assert caught.value.code is ErrorCode.WRITE_FAILED
    assert snapshot(tmp_path) == before


def test_apply_plan_refuses_a_plan_that_leaves_the_prompts_directory(
    tmp_path: Path,
) -> None:
    """Nothing is written when a path escapes."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    plan = Plan(operations=(WriteFile(tmp_path / "outside.md", "x", is_new=True),))

    with pytest.raises(PromptverseError) as caught:
        apply_plan(plan, prompts)

    assert caught.value.code is ErrorCode.PATH_ESCAPE
    assert not (tmp_path / "outside.md").exists()


def new_prompt_plan(prompts: Path) -> Plan:
    """Build the plan add will use: files in a temp directory, then a rename."""
    staging = prompts / ".promptverse-tmp-new"
    return Plan(
        operations=(
            WriteFile(staging / "PROMPT.md", "notes\n", is_new=True),
            WriteFile(staging / "VERSION", "", is_new=True),
            RenameDir(staging, prompts / "onboarding"),
        )
    )


def test_apply_plan_builds_a_new_prompt_in_a_temp_directory_then_renames_it(
    tmp_path: Path,
) -> None:
    """The final directory appears whole, and the staging directory is gone."""
    apply_plan(new_prompt_plan(tmp_path), tmp_path, token=CountingToken())

    assert snapshot(tmp_path) == {
        "onboarding": None,
        "onboarding/PROMPT.md": b"notes\n",
        "onboarding/VERSION": b"",
    }


def test_apply_plan_removes_the_staging_directory_when_the_final_rename_fails(
    tmp_path: Path,
) -> None:
    """A failed add leaves no half-built prompt behind."""
    with pytest.raises(PromptverseError):
        apply_plan(
            new_prompt_plan(tmp_path),
            tmp_path,
            rename=FailingRename({3}, OSError("boom")),
            token=CountingToken(),
        )

    assert snapshot(tmp_path) == {}


def test_apply_plan_only_warns_when_a_backup_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The changes are complete, so a stuck backup is a warning and not an error."""
    (tmp_path / "VERSION").write_text("old\n")

    def refuse(backup: Path) -> None:
        """Stand in for the backup cleanup and fail."""
        raise OSError("stuck")

    monkeypatch.setattr(apply_module, "_discard", refuse)
    plan = Plan(operations=(WriteFile(tmp_path / "VERSION", "new\n", is_new=False),))

    with caplog.at_level(logging.WARNING):
        apply_plan(plan, tmp_path, token=CountingToken())

    assert (tmp_path / "VERSION").read_text() == "new\n"
    assert "could not remove backup" in caplog.text


def test_apply_plan_creates_a_directory_and_its_missing_parents(tmp_path: Path) -> None:
    """An empty directory appears, which a file write alone cannot do."""
    apply_plan(Plan(operations=(MakeDir(tmp_path / "a" / "b"),)), tmp_path)

    assert snapshot(tmp_path) == {"a": None, "a/b": None}


def test_apply_plan_leaves_an_existing_directory_alone(tmp_path: Path) -> None:
    """Making a directory that exists is not an error and keeps its contents."""
    (tmp_path / "keep").mkdir()
    (tmp_path / "keep" / "file.md").write_text("x")

    apply_plan(Plan(operations=(MakeDir(tmp_path / "keep"),)), tmp_path)

    assert snapshot(tmp_path) == {"keep": None, "keep/file.md": b"x"}


def test_apply_plan_refuses_to_make_a_directory_where_a_file_is(tmp_path: Path) -> None:
    """A file in the way is reported as a failed write, and nothing changes."""
    (tmp_path / "taken").write_text("x")
    before = snapshot(tmp_path)

    with pytest.raises(PromptverseError) as caught:
        apply_plan(Plan(operations=(MakeDir(tmp_path / "taken"),)), tmp_path)

    assert caught.value.code is ErrorCode.WRITE_FAILED
    assert snapshot(tmp_path) == before


def test_apply_plan_removes_the_directories_it_made_when_a_later_step_fails(
    tmp_path: Path,
) -> None:
    """A rollback leaves no empty directories behind."""
    plan = Plan(
        operations=(
            MakeDir(tmp_path / "new" / "deep"),
            WriteFile(tmp_path / "file.md", "x", is_new=True),
        )
    )

    with pytest.raises(PromptverseError):
        apply_plan(
            plan,
            tmp_path,
            rename=FailingRename({1}, OSError("boom")),
            token=CountingToken(),
        )

    assert snapshot(tmp_path) == {}


def test_a_system_error_names_the_reason_and_the_folder_not_the_temp_file(
    tmp_path: Path,
) -> None:
    """The message points at the folder that could not be written."""
    build_tree(tmp_path)
    temp_file = tmp_path / "bot" / f"{TEMP_PREFIX}abc"
    denied = OSError(13, "Permission denied", str(temp_file))

    with pytest.raises(PromptverseError) as caught:
        apply_plan(
            mixed_plan(tmp_path),
            tmp_path,
            rename=FailingRename({1}, denied),
            token=CountingToken(),
        )

    assert caught.value.message == (
        f"could not apply the changes: Permission denied in {tmp_path.name}/bot"
    )
