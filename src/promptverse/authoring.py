"""Building the plans for the commands that create and change prompts."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from promptverse.activation import check_draft, input_warnings, seal_version
from promptverse.changelog import update_changelog
from promptverse.config import CONFIG_FILE, render_config, resolve_dir
from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning
from promptverse.frontmatter import render_document
from promptverse.graph import build_graph
from promptverse.hashing import normalize_newlines
from promptverse.ids import next_id
from promptverse.model import (
    MESSAGE_MAX_LENGTH,
    ROOT_TYPE,
    Version,
    version_to_document,
)
from promptverse.plan import MakeDir, Plan, RenameDir, WriteFile
from promptverse.pointers import render_active
from promptverse.promptdoc import PromptInfo, render_prompt_md
from promptverse.resolve import resolve_target, validate_name
from promptverse.store import (
    ACTIVE_FILE,
    PROMPT_FILE,
    TEMP_PREFIX,
    VERSION_SUFFIX,
    PromptState,
)

INIT_LABEL = "init"
DEFAULT_MESSAGE = "Initial version"
NO_ACTIVE_NOTE = "VERSION stays empty until the first upgrade"
ACTIVE_NOTE = "the root is sealed and VERSION points at it"


def plan_init(
    root: Path, directory: str, *, config_exists: bool, dir_exists: bool, force: bool
) -> Plan:
    """Plan the files and folder that ``prompt init`` creates.

    Args:
        root: The project root, which is the current directory.
        directory: The ``--dir`` value, relative to the root.
        config_exists: Whether ``prompts.toml`` already exists in the root.
        dir_exists: Whether the prompts directory already exists.
        force: Whether an existing ``prompts.toml`` may be overwritten.

    Returns:
        A plan that writes ``prompts.toml`` and makes the prompts directory if it
        is missing. An existing directory is left alone.

    Raises:
        PromptverseError: With ``E_CONFIG_EXISTS`` if the config exists and
            ``force`` is not set, ``E_DIR_OUTSIDE_PROJECT`` if the directory
            leaves the project, or ``E_FIELD`` if it is the project root itself.
    """
    if config_exists and not force:
        raise PromptverseError(
            ErrorCode.CONFIG_EXISTS,
            f"{CONFIG_FILE} already exists in {root}",
            ["use --force to overwrite it"],
        )
    prompts_dir = resolve_dir(directory, root, INIT_LABEL)
    if prompts_dir == root:
        raise PromptverseError(
            ErrorCode.FIELD,
            f"{INIT_LABEL}: dir must be a folder inside the project, not the root",
            ["prompts would then sit beside your other project files"],
        )
    operations: list[WriteFile | MakeDir] = [
        WriteFile(
            root / CONFIG_FILE,
            render_config(prompts_dir.relative_to(root).as_posix()),
            is_new=not config_exists,
        )
    ]
    if not dir_exists:
        operations.append(MakeDir(prompts_dir))
    return Plan(operations=tuple(operations))


def validate_message(message: str) -> str:
    """Check the message of a new version.

    Args:
        message: The text given with ``-m``.

    Returns:
        The message without surrounding spaces.

    Raises:
        PromptverseError: With ``E_BAD_MESSAGE`` if it is empty, has several lines
            or is longer than 200 characters.
    """
    text = message.strip()
    if not text or "\n" in text or "\r" in text:
        raise PromptverseError(
            ErrorCode.BAD_MESSAGE,
            "the message must be one non-empty line",
            ["write what changed in a single short sentence"],
        )
    if len(text) > MESSAGE_MAX_LENGTH:
        raise PromptverseError(
            ErrorCode.BAD_MESSAGE,
            f"the message is {len(text)} characters, the limit is {MESSAGE_MAX_LENGTH}",
        )
    return text


@dataclass(frozen=True)
class NewPrompt:
    """What ``prompt add`` is about to create.

    Attributes:
        plan: The operations that build the prompt directory.
        version_id: The ID given to the root version.
        preview: The same files at their final paths, for ``--dry-run``, so the
            random staging name is never shown.
        activated: Whether the root is sealed and active.
        warnings: Notes for stderr, such as placeholders missing from the inputs.
    """

    plan: Plan
    version_id: str
    preview: Plan
    activated: bool = False
    warnings: tuple[str, ...] = ()


def require_new_prompt(name: str, exists: bool) -> None:
    """Refuse to add a prompt whose name is bad or already taken.

    The CLI calls this before it asks any questions, so nobody types answers that
    can only end in an error.

    Args:
        name: The prompt name.
        exists: Whether a directory for it already exists.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` or ``E_PROMPT_EXISTS``.
    """
    validate_name(name)
    if exists:
        raise PromptverseError(
            ErrorCode.PROMPT_EXISTS,
            f"a prompt named '{name}' already exists",
            ["use 'prompt update' to add a version to it"],
        )


def plan_add(
    prompts_dir: Path,
    name: str,
    info: PromptInfo,
    message: str,
    body: str,
    now: datetime,
    token: str,
    *,
    exists: bool,
    activate: bool = False,
) -> NewPrompt:
    """Plan a new prompt: PROMPT.md, a draft root version and an empty VERSION.

    The files are written into a staging directory inside the prompts directory,
    and that directory is renamed to the prompt name as the last step, so a
    failure never leaves a half-made prompt.

    Args:
        prompts_dir: The prompts directory.
        name: The prompt name.
        info: The description for PROMPT.md.
        message: The root version's message.
        body: The root version's text. Newlines are normalized.
        now: The current time, which gives the root its ID.
        token: A random suffix for the staging directory name.
        exists: Whether a directory for this prompt already exists.
        activate: Whether to seal the root and make it active, with the checks of
            ``upgrade``. A template or empty body is refused, and nothing is planned.

    Returns:
        The plan and the new root's ID.

    Raises:
        PromptverseError: With ``E_BAD_NAME``, ``E_PROMPT_EXISTS`` or
            ``E_BAD_MESSAGE``, or the draft errors when activating a root that is
            not ready.
    """
    require_new_prompt(name, exists)
    version_id = next_id(now, None, set())
    version = Version(
        id=version_id,
        type=ROOT_TYPE,
        message=validate_message(message),
        parent=None,
        body=normalize_newlines(body),
    )
    warnings: tuple[str, ...] = ()
    if activate:
        check_draft(version, None, force=False)
        version = seal_version(version, now)
        warnings = input_warnings(info.inputs, version.body)
    files = {
        PROMPT_FILE: render_prompt_md(info, [version]),
        f"{version_id}{VERSION_SUFFIX}": render_document(version_to_document(version)),
        ACTIVE_FILE: render_active(version_id) if activate else "",
    }
    staging = prompts_dir / f"{TEMP_PREFIX}{token}"
    final = prompts_dir / name
    build = tuple(
        WriteFile(staging / file, text, is_new=True) for file, text in files.items()
    )
    show = tuple(
        WriteFile(final / file, text, is_new=True) for file, text in files.items()
    )
    return NewPrompt(
        plan=Plan(operations=(*build, RenameDir(staging, final))),
        version_id=version_id,
        preview=Plan(
            operations=show, notes=(ACTIVE_NOTE if activate else NO_ACTIVE_NOTE,)
        ),
        activated=activate,
        warnings=warnings,
    )


def default_title(name: str) -> str:
    """Make a display title from a prompt name.

    Args:
        name: The prompt name, such as ``user_onboarding``.

    Returns:
        The name with underscores and hyphens turned into spaces.
    """
    return name.replace("_", " ").replace("-", " ")


def validate_type(version_type: str, allowed: tuple[str, ...]) -> str:
    """Check the ``--type`` of a new version.

    Args:
        version_type: The type given or defaulted.
        allowed: The configured types.

    Returns:
        The type, unchanged.

    Raises:
        PromptverseError: With ``E_BAD_TYPE`` if it is ``initial`` or not configured.
    """
    if version_type == ROOT_TYPE or version_type not in allowed:
        reason = (
            "is reserved for roots"
            if version_type == ROOT_TYPE
            else "is not configured"
        )
        raise PromptverseError(
            ErrorCode.BAD_TYPE,
            f"the type '{version_type}' {reason}",
            [f"types are: {', '.join(allowed)}"],
        )
    return version_type


def select_parent(state: PromptState, token: str | None) -> str:
    """Pick the version a new version is derived from.

    Args:
        state: The prompt as read from disk.
        token: The ``--version`` value, or None to use the active version.

    Returns:
        The ID of the parent.

    Raises:
        PromptverseError: With ``E_NO_ACTIVE`` when nothing is active and no version
            was given, or the resolution errors for a token that matches nothing.
    """
    if token is not None:
        return resolve_target(build_graph(state.versions.values()), state.tags, token)
    if state.active is None:
        raise PromptverseError(
            ErrorCode.NO_ACTIVE,
            "nothing is active, so there is no parent to derive from",
            ["pass --version PARENT"],
        )
    if state.active not in state.versions:
        raise PromptverseError(
            ErrorCode.ACTIVE_MISSING,
            f"VERSION names {state.active}, which does not exist",
            ["run: prompt validate"],
        )
    return state.active


@dataclass(frozen=True)
class NewVersion:
    """What ``prompt update`` is about to create.

    Attributes:
        plan: The new version file and the refreshed changelog.
        version_id: The ID of the new draft.
        parent_id: The version it is derived from.
        drafts: The drafts that already existed, which the user is asked about.
        warnings: Notes for stderr, such as a PROMPT.md without changelog markers.
    """

    plan: Plan
    version_id: str
    parent_id: str
    drafts: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def plan_update(
    state: PromptState, parent_id: str, message: str, version_type: str, now: datetime
) -> NewVersion:
    """Plan a new draft derived from a version.

    The draft starts as an exact copy of its parent's body and config, so the author
    can edit it. ``VERSION`` is never changed.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        parent_id: The version to derive from. It must exist.
        message: The one line description of the change.
        version_type: A configured type, already checked.
        now: The current time, which gives the new version its ID.

    Returns:
        The plan, the new ID and the drafts that already existed.

    Raises:
        PromptverseError: With ``E_BAD_MESSAGE``, or ``E_FRONTMATTER`` if PROMPT.md
            exists but its front matter is broken.
    """
    parent = state.versions[parent_id]
    version = Version(
        id=next_id(now, parent_id, set(state.versions)),
        type=version_type,
        message=validate_message(message),
        parent=parent_id,
        body=parent.body,
        config=parent.config,
    )
    path = state.path / f"{version.id}{VERSION_SUFFIX}"
    operations = [
        WriteFile(path, render_document(version_to_document(version)), is_new=True)
    ]
    warnings: tuple[str, ...] = ()
    if state.prompt_md is not None:
        everything = [*state.versions.values(), version]
        updated = update_changelog(state.prompt_md, everything, PROMPT_FILE)
        if updated is None:
            warnings = (
                format_warning(
                    WarningCode.CHANGELOG_MARKERS,
                    "PROMPT.md has no changelog markers, so the changelog is stale",
                ),
            )
        else:
            operations.append(
                WriteFile(state.path / PROMPT_FILE, updated, is_new=False)
            )
    drafts = tuple(
        sorted(item.id for item in state.versions.values() if not item.is_sealed)
    )
    return NewVersion(Plan(tuple(operations)), version.id, parent_id, drafts, warnings)
