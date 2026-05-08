"""Applying a plan to the filesystem, all or nothing on a best-effort basis."""

import logging
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from promptverse.store import TEMP_PREFIX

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
