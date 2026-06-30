"""Planning the small commands that tidy a project: rename and sync."""

from pathlib import Path

from promptverse.changelog import update_changelog
from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning
from promptverse.frontmatter import BOM
from promptverse.hashing import normalize_newlines
from promptverse.plan import Change, Plan, RenameDir, WriteFile
from promptverse.resolve import validate_name
from promptverse.store import PROMPT_FILE, PromptState, prompt_path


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
