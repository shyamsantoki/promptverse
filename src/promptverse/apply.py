"""Applying a plan to the filesystem, all or nothing on a best-effort basis."""

import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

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
