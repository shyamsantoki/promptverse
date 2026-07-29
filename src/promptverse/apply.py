"""Applying a plan to the filesystem, all or nothing on a best-effort basis."""

import logging
import os
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import assert_never

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import (
    DeleteDir,
    DeleteFile,
    MakeDir,
    Operation,
    Plan,
    RenameDir,
    WriteFile,
    check_inside,
)
from promptverse.store import BACKUP_PREFIX, TEMP_PREFIX

TOKEN_BYTES = 6

logger = logging.getLogger(__name__)

Renamer = Callable[[Path, Path], None]
TokenSource = Callable[[], str]


def default_rename(source: Path, target: Path) -> None:
    """Move a file or directory, replacing a file at the target.

    Args:
        source: What to move.
        target: Where to move it.
    """
    source.replace(target)


def default_token() -> str:
    """Make a random suffix for a temporary or backup name.

    Returns:
        Twelve hex characters.
    """
    return secrets.token_hex(TOKEN_BYTES)


@dataclass
class _Journal:
    """What an apply has done so far, so it can be undone or finished.

    Attributes:
        rename: The function that moves files and directories.
        token: The source of random name suffixes.
        undo: Steps that reverse what was done, in the order they were done.
        pending_temps: Temporary files written but not yet moved into place.
        backups: Originals moved aside, to delete once everything succeeded.
        created_dirs: Directories this apply created, outermost first.
    """

    rename: Renamer
    token: TokenSource
    undo: list[Callable[[], None]] = field(default_factory=list)
    pending_temps: list[Path] = field(default_factory=list)
    backups: list[Path] = field(default_factory=list)
    created_dirs: list[Path] = field(default_factory=list)


def _make_dirs(directory: Path, journal: _Journal) -> None:
    """Create a directory and any missing parents, remembering what was new.

    Args:
        directory: The directory that must exist.
        journal: Where created directories are recorded.
    """
    missing = [path for path in (directory, *directory.parents) if not path.exists()]
    for path in reversed(missing):
        path.mkdir()
        journal.created_dirs.append(path)


def _write_temp(path: Path, content: str, journal: _Journal) -> Path:
    """Write new content to a temporary file next to its destination.

    The file is flushed and synced, so the later rename cannot expose a file
    that is only half on disk.

    Args:
        path: The destination the content is meant for.
        content: The text to write, as UTF-8 with LF newlines.
        journal: Where the temporary file is recorded.

    Returns:
        The path of the temporary file.
    """
    _make_dirs(path.parent, journal)
    temp = path.parent / f"{TEMP_PREFIX}{journal.token()}"
    journal.pending_temps.append(temp)
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    return temp


def _park(path: Path, backup_name: str, journal: _Journal) -> None:
    """Move an original aside so it can be restored or deleted later.

    Args:
        path: The file or directory to move.
        backup_name: The name to give it in the same folder.
        journal: Where the backup and the way to undo the move are recorded.
    """
    backup = path.parent / backup_name
    journal.rename(path, backup)
    journal.backups.append(backup)
    journal.undo.append(partial(journal.rename, backup, path))


def _replace_file(path: Path, temp: Path, journal: _Journal) -> None:
    """Put a written temporary file in place of a file, or where none existed.

    Args:
        path: The destination.
        temp: The temporary file holding the new content.
        journal: The record of this apply.
    """
    if path.exists():
        _park(path, f"{BACKUP_PREFIX}{journal.token()}", journal)
    journal.rename(temp, path)
    journal.pending_temps.remove(temp)
    journal.undo.append(partial(path.unlink))


def _remove_file(path: Path, journal: _Journal) -> None:
    """Delete a file by moving it aside, so the delete can be undone.

    Args:
        path: The file to delete.
        journal: The record of this apply.
    """
    _park(path, f"{BACKUP_PREFIX}{journal.token()}", journal)


def _rename_dir(source: Path, target: Path, journal: _Journal) -> None:
    """Rename a directory, refusing to replace an existing one.

    Args:
        source: The directory to rename.
        target: Its new path, which must not exist.
        journal: The record of this apply.

    Raises:
        FileExistsError: If the target already exists.
    """
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    journal.rename(source, target)
    journal.undo.append(partial(journal.rename, target, source))


def _remove_dir(path: Path, journal: _Journal) -> None:
    """Delete a directory by moving it aside, so the delete can be undone.

    Args:
        path: The directory to delete.
        journal: The record of this apply.
    """
    _park(path, f"{BACKUP_PREFIX}{path.name}-{journal.token()}", journal)


def _make_dir(path: Path, journal: _Journal) -> None:
    """Create a directory, recording what was new so a rollback can remove it.

    Args:
        path: The directory to create. An existing directory is left alone.
        journal: The record of this apply.

    Raises:
        NotADirectoryError: If the path exists and is not a directory.
    """
    if path.exists() and not path.is_dir():
        raise NotADirectoryError(f"{path} exists and is not a directory")
    _make_dirs(path, journal)


def _stage(operation: Operation, journal: _Journal) -> Path | None:
    """Do the part of an operation that does not touch any original.

    Args:
        operation: The operation to prepare.
        journal: The record of this apply.

    Returns:
        The temporary file for a write, else None.
    """
    if isinstance(operation, WriteFile):
        return _write_temp(operation.path, operation.content, journal)
    return None


def _execute(operation: Operation, temp: Path | None, journal: _Journal) -> None:
    """Carry out one prepared operation.

    Args:
        operation: The operation to run.
        temp: The temporary file made by ``_stage`` for a write, else None.
        journal: The record of this apply.
    """
    match operation:
        case WriteFile():
            if temp is None:
                raise ValueError("a write needs its staged temporary file")
            _replace_file(operation.path, temp, journal)
        case DeleteFile():
            _remove_file(operation.path, journal)
        case RenameDir():
            _rename_dir(operation.source, operation.target, journal)
        case DeleteDir():
            _remove_dir(operation.path, journal)
        case MakeDir():
            _make_dir(operation.path, journal)
        case _:
            assert_never(operation)


def _rollback(journal: _Journal) -> list[str]:
    """Undo everything done so far and remove leftovers.

    Every step is tried even if an earlier one fails, so as much as possible is
    restored.

    Args:
        journal: The record of this apply.

    Returns:
        A description of each step that failed, empty if all went well.
    """
    failures: list[str] = []
    steps = [*reversed(journal.undo)]
    steps.extend(
        partial(temp.unlink, missing_ok=True) for temp in journal.pending_temps
    )
    steps.extend(path.rmdir for path in reversed(journal.created_dirs))
    for step in steps:
        try:
            step()
        except OSError as err:
            failures.append(str(err))
    return failures


def _discard(backup: Path) -> None:
    """Delete a backup file or directory.

    Args:
        backup: The backup to remove.
    """
    if backup.is_dir():
        shutil.rmtree(backup)
    else:
        backup.unlink()


def _finish(journal: _Journal) -> None:
    """Delete the backups once every change has been made.

    A backup that cannot be deleted is reported but is not an error, because the
    changes themselves are complete.

    Args:
        journal: The record of this apply.
    """
    for backup in journal.backups:
        try:
            _discard(backup)
        except OSError as err:
            logger.warning("could not remove backup %s: %s", backup, err)


def _describe_failure(cause: OSError, prompts_dir: Path) -> str:
    """Say why a write failed without naming the temporary file it was writing.

    Args:
        cause: The error that stopped the apply.
        prompts_dir: The prompts directory, which the folder is shown relative to.

    Returns:
        The reason such as ``Permission denied``, followed by ``in <folder>`` when
        the error names a file. Without a reason from the system, the error text.
    """
    reason = cause.strerror or str(cause)
    if cause.filename is None:
        return reason
    folder = Path(str(cause.filename)).parent
    if folder.is_relative_to(prompts_dir.parent):
        folder = folder.relative_to(prompts_dir.parent)
    return f"{reason} in {folder.as_posix()}"


def _write_failed(
    cause: OSError, failures: list[str], prompts_dir: Path
) -> PromptverseError:
    """Build the error for an apply that was rolled back.

    Args:
        cause: The error that stopped the apply.
        failures: What could not be restored, empty if everything was.
        prompts_dir: The prompts directory.

    Returns:
        An ``E_WRITE_FAILED`` error ready to be raised.
    """
    if not failures:
        hints = ["nothing was changed"]
    else:
        hints = [
            f"restoring failed: {'; '.join(failures)}",
            f"files named {BACKUP_PREFIX}* hold the originals",
        ]
    message = f"could not apply the changes: {_describe_failure(cause, prompts_dir)}"
    return PromptverseError(ErrorCode.WRITE_FAILED, message, hints)


def apply_plan(
    plan: Plan,
    prompts_dir: Path,
    rename: Renamer = default_rename,
    token: TokenSource = default_token,
) -> None:
    """Run a plan so that either every change is made or none is.

    New content is written to temporary files first, then originals are moved
    aside and the new files moved in. If anything fails, the steps are undone in
    reverse and ``E_WRITE_FAILED`` is raised. Backups are deleted only at the end.
    A kill between steps can leave ``.promptverse-*`` files, which ``validate``
    reports.

    Args:
        plan: The plan to run.
        prompts_dir: The prompts directory. Nothing outside it may be touched.
        rename: Moves files and directories. Tests pass one that fails on demand.
        token: Makes random name suffixes. Tests pass a fixed one.

    Raises:
        PromptverseError: With ``E_PATH_ESCAPE`` if the plan leaves the prompts
            directory, or ``E_WRITE_FAILED`` if the changes were rolled back.
    """
    check_inside(plan, prompts_dir)
    journal = _Journal(rename=rename, token=token)
    try:
        staged = [_stage(operation, journal) for operation in plan.operations]
        for operation, temp in zip(plan.operations, staged, strict=True):
            _execute(operation, temp, journal)
    except OSError as err:
        raise _write_failed(err, _rollback(journal), prompts_dir) from err
    except BaseException:
        _rollback(journal)
        raise
    _finish(journal)
