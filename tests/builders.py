"""Builders shared by the tests: versions and prompt states made in memory."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from promptverse.cli.env import Environment
from promptverse.hashing import compute_hash
from promptverse.ids import FixedClock
from promptverse.model import Version
from promptverse.store import LoadProblem, PromptState

FIRST = "20251130T190234Z"
SECOND = "20251201T101500Z"
THIRD = "20251202T140000Z"
SEALED_AT = "20251204T163000Z"


def make_version(
    version_id: str,
    parent: str | None,
    *,
    body: str = "text\n",
    config: Mapping[str, object] | None = None,
    sealed: bool = False,
    extra: Mapping[str, object] | None = None,
) -> Version:
    """Build a version, sealed with a correct hash when asked."""
    return Version(
        id=version_id,
        type="initial" if parent is None else "fix",
        message="a change",
        parent=parent,
        body=body,
        config=config,
        sha256=compute_hash(body, config) if sealed else None,
        sealed_at=SEALED_AT if sealed else None,
        extra=extra or {},
    )


def make_state(
    *versions: Version,
    active: str | None = None,
    tags: Mapping[str, str] | None = None,
    prompt_md: str | None = None,
    errors: Sequence[LoadProblem] = (),
    bad_version_files: Sequence[str] = (),
    stale_files: Sequence[str] = (),
    stray_files: Sequence[str] = (),
) -> PromptState:
    """Build a PromptState in memory, so checks can be tested without a disk."""
    return PromptState(
        name="onboarding",
        path=Path("/project/prompts/onboarding"),
        versions={version.id: version for version in versions},
        active=active,
        tags=tags or {},
        prompt_md=prompt_md,
        errors=tuple(errors),
        bad_version_files=tuple(bad_version_files),
        stale_files=tuple(stale_files),
        stray_files=tuple(stray_files),
    )


def make_environment(
    cwd: Path,
    environ: Mapping[str, str] | None = None,
    *,
    interactive: bool = False,
    color_terminal: bool = False,
) -> Environment:
    """Build an Environment for a test, with a fixed clock and no terminal."""
    return Environment(
        cwd=cwd,
        environ=environ or {},
        clock=FixedClock(datetime(2025, 12, 1, 10, 0, 0, tzinfo=UTC)),
        stdin_is_tty=interactive,
        stdout_is_tty=color_terminal,
        stdout_encoding="utf-8",
        zone=None,
    )
