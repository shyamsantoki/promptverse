"""Reading prompt directories from disk and applying plans to them."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.ids import is_valid_id
from promptverse.model import Version, version_from_document
from promptverse.pointers import parse_active, parse_tags
from promptverse.resolve import NAME_PATTERN, validate_name

PROMPT_FILE = "PROMPT.md"
ACTIVE_FILE = "VERSION"
TAGS_FILE = "TAGS"
VERSION_SUFFIX = ".md"
TEMP_PREFIX = ".promptverse-tmp-"
BACKUP_PREFIX = ".promptverse-bak-"
TEMP_PREFIXES = (TEMP_PREFIX, BACKUP_PREFIX)

# The shape of an ID, without checking that it is a real date.
ID_SHAPE = re.compile(r"[0-9]{8}T[0-9]{6}Z")


class EntryKind(StrEnum):
    """What a file in a prompt directory is."""

    VERSION = "version"
    BAD_VERSION_ID = "bad_version_id"
    PROMPT_MD = "prompt_md"
    ACTIVE = "active"
    TAGS = "tags"
    TEMP = "temp"
    STRAY = "stray"


def classify_name(name: str) -> EntryKind:
    """Say what a file name in a prompt directory stands for.

    Args:
        name: The bare file name.

    Returns:
        ``VERSION`` for a valid ID plus ``.md``, ``BAD_VERSION_ID`` for a name
        shaped like one whose date is impossible, the three known files, ``TEMP``
        for leftovers of an interrupted write, and ``STRAY`` for anything else.
    """
    known = {
        PROMPT_FILE: EntryKind.PROMPT_MD,
        ACTIVE_FILE: EntryKind.ACTIVE,
        TAGS_FILE: EntryKind.TAGS,
    }
    if name in known:
        return known[name]
    if name.startswith(TEMP_PREFIXES):
        return EntryKind.TEMP
    stem = name.removesuffix(VERSION_SUFFIX)
    if stem != name and ID_SHAPE.fullmatch(stem):
        return EntryKind.VERSION if is_valid_id(stem) else EntryKind.BAD_VERSION_ID
    return EntryKind.STRAY


def _is_below(path: Path, root: Path) -> bool:
    """Tell whether a path, with symlinks followed, lies strictly below a folder.

    Args:
        path: The path to check. It does not have to exist.
        root: The folder it must stay inside.

    Returns:
        True if the resolved path is inside the resolved folder and not the folder.
    """
    resolved_root = root.resolve()
    resolved = path.resolve()
    return resolved != resolved_root and resolved.is_relative_to(resolved_root)


def prompt_path(prompts_dir: Path, name: str) -> Path:
    """Build the directory path of a prompt, after checking the name.

    The name is validated before any path is built, and the result is resolved
    so a symlink that leads out of the prompts directory is refused.

    Args:
        prompts_dir: The prompts directory from the config.
        name: The prompt name.

    Returns:
        The path ``prompts_dir/name``. The directory may not exist.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` if the name is not valid, or
            ``E_PATH_ESCAPE`` if the path leads outside the prompts directory.
    """
    path = prompts_dir / validate_name(name)
    if not _is_below(path, prompts_dir):
        raise PromptverseError(
            ErrorCode.PATH_ESCAPE,
            f"{path} leads outside the prompts directory {prompts_dir}",
        )
    return path


def list_prompt_names(prompts_dir: Path) -> list[str]:
    """List the prompts in the prompts directory.

    Files, directories whose names are not valid prompt names (including the
    temporary ones), and symlinks that lead outside are not prompts.

    Args:
        prompts_dir: The prompts directory. It may not exist yet.

    Returns:
        The prompt names in ascending order.
    """
    if not prompts_dir.is_dir():
        return []
    return sorted(
        entry.name
        for entry in prompts_dir.iterdir()
        if NAME_PATTERN.fullmatch(entry.name)
        and entry.is_dir()
        and _is_below(entry, prompts_dir)
    )


def _entry_kind(entry: Path, directory: Path) -> EntryKind:
    """Classify a directory entry, treating anything unsafe as stray.

    Only regular files can be the known files or versions. A subdirectory, or a
    symlink that points outside the prompt directory, is stray, so it is never
    read or followed.

    Args:
        entry: The path of the entry.
        directory: The prompt directory that holds it.

    Returns:
        The kind from its name, or ``STRAY`` if it is not a safe regular file.
    """
    kind = classify_name(entry.name)
    if kind in (EntryKind.STRAY, EntryKind.TEMP):
        return kind
    if entry.is_symlink() and not _is_below(entry, directory):
        return EntryKind.STRAY
    return kind if entry.is_file() else EntryKind.STRAY


def scan_directory(directory: Path) -> Mapping[EntryKind, tuple[str, ...]]:
    """Group the entries of a prompt directory by kind.

    Args:
        directory: The prompt directory.

    Returns:
        For every kind, the names of the entries of that kind in ascending order.
        Kinds with no entries map to an empty tuple.
    """
    names: dict[EntryKind, list[str]] = {kind: [] for kind in EntryKind}
    for entry in directory.iterdir():
        names[_entry_kind(entry, directory)].append(entry.name)
    return {kind: tuple(sorted(found)) for kind, found in names.items()}


@dataclass(frozen=True)
class LoadProblem:
    """A file in a prompt directory that could not be loaded.

    Attributes:
        file: The file name inside the prompt directory.
        error: Why it failed.
    """

    file: str
    error: PromptverseError


@dataclass(frozen=True)
class PromptState:
    """Everything read from one prompt directory.

    A broken file does not stop the others from loading, so ``validate`` can
    report every problem in one run. Commands that change things call
    ``ensure_loadable`` first.

    Attributes:
        name: The prompt name.
        path: The prompt directory.
        versions: The versions that loaded, by ID.
        active: The text of the VERSION file, or None if blank or missing.
        tags: Tag names mapped to version IDs.
        prompt_md: The text of PROMPT.md, or None if the file is missing.
        errors: The files that failed to load, such as a broken version file.
        bad_version_files: Names shaped like a version file with an impossible date.
        stale_files: Leftover temporary and backup entries.
        stray_files: Entries the tool does not recognize.
    """

    name: str
    path: Path
    versions: Mapping[str, Version]
    active: str | None
    tags: Mapping[str, str]
    prompt_md: str | None
    errors: tuple[LoadProblem, ...] = ()
    bad_version_files: tuple[str, ...] = ()
    stale_files: tuple[str, ...] = ()
    stray_files: tuple[str, ...] = ()

    def ensure_loadable(self) -> None:
        """Stop a command from acting on a prompt that did not load cleanly.

        Raises:
            PromptverseError: The first load error, or ``E_BAD_VERSION_ID`` for a
                file named like a version whose date is impossible.
        """
        if self.errors:
            raise self.errors[0].error
        if self.bad_version_files:
            raise PromptverseError(
                ErrorCode.BAD_VERSION_ID,
                f"{self.bad_version_files[0]} looks like a version file but is not "
                "a valid UTC date and time",
                ["rename or remove it"],
            )


def _read_text(path: Path) -> str:
    """Read a UTF-8 text file, dropping a byte order mark.

    Args:
        path: The file to read.

    Returns:
        The text, with the newlines as stored.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the bytes are not UTF-8.
    """
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as err:
        raise PromptverseError(
            ErrorCode.FRONTMATTER, f"{path.name}: not valid UTF-8 text"
        ) from err


def _load_versions(
    directory: Path, file_names: Sequence[str]
) -> tuple[dict[str, Version], list[LoadProblem]]:
    """Load every version file, keeping the ones that fail as errors.

    Args:
        directory: The prompt directory.
        file_names: The version file names, such as ``20251130T190234Z.md``.

    Returns:
        The versions that loaded by ID, and the errors of those that did not.
    """
    versions: dict[str, Version] = {}
    errors: list[LoadProblem] = []
    for file_name in file_names:
        try:
            document = parse_document(_read_text(directory / file_name), file_name)
            version = version_from_document(
                file_name.removesuffix(VERSION_SUFFIX), document, file_name
            )
        except PromptverseError as err:
            errors.append(LoadProblem(file_name, err))
        else:
            versions[version.id] = version
    return versions, errors


def _load_tags(
    directory: Path, file_names: Sequence[str]
) -> tuple[dict[str, str], list[LoadProblem]]:
    """Load the TAGS file if there is one.

    Args:
        directory: The prompt directory.
        file_names: The TAGS entries found, none or one.

    Returns:
        The tags, and the parse error if the file is malformed.
    """
    if not file_names:
        return {}, []
    try:
        return parse_tags(_read_text(directory / file_names[0]), file_names[0]), []
    except PromptverseError as err:
        return {}, [LoadProblem(file_names[0], err)]


def _read_optional(
    directory: Path, file_names: Sequence[str]
) -> tuple[str | None, list[LoadProblem]]:
    """Read a file that may be absent, recording it when it cannot be decoded.

    Args:
        directory: The prompt directory.
        file_names: The matching entries found, none or one.

    Returns:
        The text, or None when the file is absent or unreadable, and the load
        problem when it could not be decoded.
    """
    if not file_names:
        return None, []
    try:
        return _read_text(directory / file_names[0]), []
    except PromptverseError as err:
        return None, [LoadProblem(file_names[0], err)]


def _not_found(prompts_dir: Path, name: str) -> PromptverseError:
    """Build the error for a prompt that has no directory.

    Args:
        prompts_dir: The prompts directory.
        name: The prompt name that was asked for.

    Returns:
        An ``E_PROMPT_NOT_FOUND`` error that lists the prompts that do exist.
    """
    existing = list_prompt_names(prompts_dir)
    hint = (
        f"existing prompts: {', '.join(existing)}"
        if existing
        else "no prompts yet, run: prompt add --name NAME"
    )
    return PromptverseError(
        ErrorCode.PROMPT_NOT_FOUND, f"no prompt named '{name}'", [hint]
    )


def require_prompt_dir(prompts_dir: Path, name: str) -> Path:
    """Return the directory of an existing prompt without reading anything in it.

    Args:
        prompts_dir: The prompts directory.
        name: The prompt name.

    Returns:
        The prompt directory.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` or ``E_PATH_ESCAPE`` for an unsafe name,
            or ``E_PROMPT_NOT_FOUND`` if there is no such directory.
    """
    path = prompt_path(prompts_dir, name)
    if not path.is_dir():
        raise _not_found(prompts_dir, name)
    return path


def read_prompt(prompts_dir: Path, name: str) -> PromptState:
    """Read one prompt directory.

    Args:
        prompts_dir: The prompts directory.
        name: The prompt name.

    Returns:
        The state of the prompt, including any load problems.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` or ``E_PATH_ESCAPE`` for an unsafe
            name, ``E_PROMPT_NOT_FOUND`` if there is no such directory, or
            ``E_FRONTMATTER`` if PROMPT.md, VERSION or TAGS is not UTF-8.
    """
    path = require_prompt_dir(prompts_dir, name)
    scan = scan_directory(path)
    versions, errors = _load_versions(path, scan[EntryKind.VERSION])
    tags, tag_errors = _load_tags(path, scan[EntryKind.TAGS])
    active_text, active_errors = _read_optional(path, scan[EntryKind.ACTIVE])
    prompt_text, prompt_errors = _read_optional(path, scan[EntryKind.PROMPT_MD])
    return PromptState(
        name=name,
        path=path,
        versions=versions,
        active=parse_active(active_text) if active_text is not None else None,
        tags=tags,
        prompt_md=prompt_text,
        errors=tuple(errors + tag_errors + active_errors + prompt_errors),
        bad_version_files=scan[EntryKind.BAD_VERSION_ID],
        stale_files=scan[EntryKind.TEMP],
        stray_files=scan[EntryKind.STRAY],
    )
