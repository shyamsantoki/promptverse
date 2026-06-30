"""Plans: the file operations a command wants to run, built without writing."""

from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from promptverse.errors import ErrorCode, PromptverseError


@dataclass(frozen=True)
class WriteFile:
    """Write a file, creating it or replacing its content.

    Attributes:
        path: Where to write.
        content: The full new text of the file.
        is_new: True if the file does not exist yet, so the summary says create
            instead of change.
    """

    path: Path
    content: str
    is_new: bool


@dataclass(frozen=True)
class DeleteFile:
    """Delete one file.

    Attributes:
        path: The file to delete.
    """

    path: Path


@dataclass(frozen=True)
class RenameDir:
    """Rename a directory.

    Attributes:
        source: The directory to rename.
        target: Its new path. It must not exist.
    """

    source: Path
    target: Path


@dataclass(frozen=True)
class DeleteDir:
    """Delete a directory and everything in it.

    Attributes:
        path: The directory to delete.
    """

    path: Path


@dataclass(frozen=True)
class MakeDir:
    """Create a directory and any missing parents.

    Attributes:
        path: The directory to create. Nothing happens if it already exists.
    """

    path: Path


type Operation = WriteFile | DeleteFile | RenameDir | DeleteDir | MakeDir


def show_path(path: Path, base: Path) -> str:
    """Format a path for display, relative to a base when it lies inside it.

    Args:
        path: The path to show.
        base: The folder to make it relative to, normally the project root.

    Returns:
        The path with forward slashes, relative to ``base`` if possible.
    """
    if path.is_relative_to(base):
        return path.relative_to(base).as_posix()
    return path.as_posix()


def describe_operation(operation: Operation, base: Path) -> str:
    """Describe one operation in a line for the plan summary.

    Args:
        operation: The operation to describe.
        base: The folder paths are shown relative to.

    Returns:
        A line such as ``create src/prompts/x/PROMPT.md``.
    """
    match operation:
        case WriteFile():
            verb = "create" if operation.is_new else "change"
            return f"{verb} {show_path(operation.path, base)}"
        case DeleteFile():
            return f"delete {show_path(operation.path, base)}"
        case RenameDir():
            source = show_path(operation.source, base)
            return f"rename {source} -> {show_path(operation.target, base)}"
        case DeleteDir():
            return f"delete directory {show_path(operation.path, base)}"
        case MakeDir():
            return f"create directory {show_path(operation.path, base)}"
        case _:
            assert_never(operation)


@dataclass(frozen=True)
class Plan:
    """Everything a command intends to do, in order.

    Attributes:
        operations: The file operations, in the order they must run.
        notes: Extra lines for the summary that explain effects the operations
            do not show on their own, such as ``VERSION: none -> <id>`` or a
            tag that moves.
    """

    operations: tuple[Operation, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Change:
    """A planned change together with what to tell the user about it.

    Attributes:
        plan: The files to write. Empty when there is nothing to do.
        summary: The line to print, such as ``upgrade: none -> <id> (sealed)`` or
            ``already active``.
        changed: Whether anything will be written.
        warnings: Notes to print to stderr that do not stop the change.
    """

    plan: Plan
    summary: str
    changed: bool
    warnings: tuple[str, ...] = ()


NO_CHANGES = "No changes."


def render_plan(plan: Plan, base: Path) -> str:
    """Write the summary printed by ``--dry-run`` and by confirmations.

    Args:
        plan: The plan to summarize.
        base: The folder paths are shown relative to.

    Returns:
        One indented line per operation, then the notes, under a heading. The
        text is ``No changes.`` for an empty plan.
    """
    lines = [describe_operation(operation, base) for operation in plan.operations]
    lines.extend(plan.notes)
    if not lines:
        return NO_CHANGES
    return "\n".join(["Planned changes:", *(f"  {line}" for line in lines)])


def _paths(operation: Operation) -> tuple[Path, ...]:
    """List every path an operation touches.

    Args:
        operation: The operation to inspect.

    Returns:
        The one path, or the source and target of a rename.
    """
    match operation:
        case RenameDir():
            return (operation.source, operation.target)
        case WriteFile() | DeleteFile() | DeleteDir() | MakeDir():
            return (operation.path,)
        case _:
            assert_never(operation)


def check_inside(plan: Plan, root: Path) -> None:
    """Refuse a plan that would touch anything outside the prompts directory.

    The check reads path text only. A path must be below ``root``, never ``root``
    itself, and must not contain a ``..`` part. Symlinks are the job of the code
    that opens the files.

    Args:
        plan: The plan to check.
        root: The prompts directory.

    Raises:
        PromptverseError: With ``E_PATH_ESCAPE`` naming the first offending path.
    """
    for operation in plan.operations:
        for path in _paths(operation):
            if ".." in path.parts or path == root or not path.is_relative_to(root):
                raise PromptverseError(
                    ErrorCode.PATH_ESCAPE,
                    f"{path} is not inside the prompts directory {root}",
                    ["a plan may only touch files below the prompts directory"],
                )
