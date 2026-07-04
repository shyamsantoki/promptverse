"""Planning the small commands that tidy a project: rename and sync."""

from pathlib import Path

from promptverse.changelog import update_changelog
from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning
from promptverse.frontmatter import BOM
from promptverse.hashing import normalize_newlines
from promptverse.plan import Change, DeleteDir, Plan, RenameDir, WriteFile
from promptverse.resolve import validate_name
from promptverse.store import (
    PROMPT_FILE,
    EntryKind,
    PromptState,
    classify_name,
    prompt_path,
    require_prompt_dir,
)


def plan_rename(prompts_dir: Path, old: str, new: str, *, new_exists: bool) -> Change:
    """Plan renaming a prompt's directory.

    Only the directory changes. No file inside mentions the prompt name, and the
    display name in PROMPT.md is left as it is.

    Args:
        prompts_dir: The prompts directory.
        old: The current name.
        new: The new name.
        new_exists: Whether a prompt with the new name already exists.

    Returns:
        The plan, the line to print and a warning that code and config which refer
        to the old name must be updated.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` for an invalid name, or
            ``E_PROMPT_EXISTS`` if the new name is taken.
    """
    source = prompt_path(prompts_dir, old)
    target = prompt_path(prompts_dir, validate_name(new))
    if new_exists:
        raise PromptverseError(
            ErrorCode.PROMPT_EXISTS,
            f"a prompt named '{new}' already exists",
            ["pick another name"],
        )
    return Change(
        plan=Plan(operations=(RenameDir(source, target),)),
        summary=f"renamed {old} -> {new}",
        changed=True,
        warnings=(f"warning: code and config that refer to '{old}' must be updated",),
    )


def plan_sync(state: PromptState) -> Change:
    """Plan regenerating the changelog region of PROMPT.md.

    Use it after a git merge or after editing a version header by hand. Nothing but
    the region between the markers changes.

    Args:
        state: The prompt as read from disk.

    Returns:
        A plan that rewrites PROMPT.md, or a no-op with ``changelog up to date``. When
        the markers are missing nothing is written and a warning says so.

    Raises:
        PromptverseError: With ``E_PROMPT_MD_MISSING`` if there is no PROMPT.md, or
            ``E_FRONTMATTER`` if its front matter is broken.
    """
    if state.prompt_md is None:
        raise PromptverseError(
            ErrorCode.PROMPT_MD_MISSING,
            f"{state.name} has no {PROMPT_FILE}, so there is no changelog to sync",
            ["restore it from git, or recreate the prompt with: prompt add"],
        )
    updated = update_changelog(state.prompt_md, state.versions.values(), PROMPT_FILE)
    if updated is None:
        warning = format_warning(
            WarningCode.CHANGELOG_MARKERS,
            "PROMPT.md has no changelog markers, so nothing was updated",
        )
        return Change(Plan(), "no changelog to update", False, (warning,))
    if updated == normalize_newlines(state.prompt_md.removeprefix(BOM)):
        return Change(Plan(), "changelog up to date", False)
    write = WriteFile(state.path / PROMPT_FILE, updated, is_new=False)
    return Change(Plan(operations=(write,)), "changelog updated", True)


MANAGED_KINDS = frozenset(
    {EntryKind.VERSION, EntryKind.PROMPT_MD, EntryKind.ACTIVE, EntryKind.TAGS}
)
UNMANAGED_MARK = "(not managed by promptverse)"


def _listing(directory: Path) -> list[str]:
    """List every file under a prompt directory, marking those the tool does not use.

    Only top-level files with a known name are managed. Anything else, including
    leftover temporary files and everything in a subfolder, is marked.

    Args:
        directory: The prompt directory.

    Returns:
        One note per file, in path order, such as ``file PROMPT.md``.
    """
    notes = []
    for path in sorted(directory.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        relative = path.relative_to(directory)
        managed = (
            len(relative.parts) == 1 and classify_name(relative.name) in MANAGED_KINDS
        )
        mark = "" if managed else f" {UNMANAGED_MARK}"
        notes.append(f"file {relative.as_posix()}{mark}")
    return notes


def plan_destroy(prompts_dir: Path, name: str) -> Change:
    """Plan removing a whole prompt directory.

    The directory is not read as a prompt, so a damaged one can be destroyed too.
    The plan lists every file in it, because deleting is the one thing git can
    undo but this tool cannot.

    Args:
        prompts_dir: The prompts directory.
        name: The prompt name.

    Returns:
        A plan that deletes the directory, with a note per file.

    Raises:
        PromptverseError: With ``E_BAD_NAME``, ``E_PATH_ESCAPE`` or
            ``E_PROMPT_NOT_FOUND``.
    """
    directory = require_prompt_dir(prompts_dir, name)
    plan = Plan(operations=(DeleteDir(directory),), notes=tuple(_listing(directory)))
    return Change(plan, f"destroyed {name}", True)
