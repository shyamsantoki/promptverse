"""Builders shared by the tests: versions and prompt states made in memory."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from click.testing import CliRunner, Result

from promptverse.cli import main
from promptverse.cli.env import Environment
from promptverse.config import render_config
from promptverse.frontmatter import render_document
from promptverse.hashing import compute_hash
from promptverse.ids import FixedClock
from promptverse.model import Version, version_to_document
from promptverse.pointers import render_active, render_tags
from promptverse.promptdoc import PromptInfo, render_prompt_md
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


def make_project(root: Path, directory: str = "prompts") -> Path:
    """Create a project folder with a config and an empty prompts directory."""
    (root / "prompts.toml").write_text(render_config(directory), encoding="utf-8")
    (root / directory).mkdir(exist_ok=True)
    return root


def write_prompt(
    prompts_dir: Path,
    name: str,
    versions: Sequence[Version],
    *,
    active: str | None = None,
    tags: Mapping[str, str] | None = None,
    info: PromptInfo | None = None,
) -> Path:
    """Write a prompt to disk from in-memory versions and return its directory.

    PROMPT.md is generated with a current changelog, so the result validates clean
    unless the arguments make it otherwise.
    """
    directory = prompts_dir / name
    directory.mkdir(parents=True)
    for version in versions:
        text = render_document(version_to_document(version))
        (directory / f"{version.id}.md").write_text(text, encoding="utf-8")
    (directory / "VERSION").write_text(render_active(active), encoding="utf-8")
    if tags:
        (directory / "TAGS").write_text(render_tags(tags), encoding="utf-8")
    prompt_md = render_prompt_md(info or PromptInfo(None, None, (), (), ()), versions)
    (directory / "PROMPT.md").write_text(prompt_md, encoding="utf-8")
    return directory


def run_cli(
    cwd: Path, *args: str, interactive: bool = False, answers: str | None = None
) -> Result:
    """Run the CLI in a folder with an injected environment and a fixed clock."""
    env = make_environment(cwd, interactive=interactive)
    return CliRunner().invoke(main, list(args), obj=env, input=answers)


def setup_bot(
    tmp_path: Path,
    versions: Sequence[Version],
    *,
    active: str | None = None,
    tags: Mapping[str, str] | None = None,
    info: PromptInfo | None = None,
) -> Path:
    """Create a project holding one prompt called bot and return the project root."""
    project = make_project(tmp_path)
    write_prompt(
        project / "prompts", "bot", versions, active=active, tags=tags, info=info
    )
    return project


def bot_file(project: Path, name: str) -> str:
    """Read a file of the bot prompt."""
    return (project / "prompts" / "bot" / name).read_text(encoding="utf-8")
