"""Planning the small commands that tidy a project: rename and sync."""

from pathlib import Path

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import Change, Plan, RenameDir
from promptverse.resolve import validate_name
from promptverse.store import prompt_path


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
