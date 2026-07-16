"""The checks behind the validate command: a loaded prompt becomes problems."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from promptverse.changelog import update_changelog
from promptverse.config import Config
from promptverse.errors import ErrorCode, PromptverseError, WarningCode
from promptverse.graph import build_graph, find_cycle, roots
from promptverse.hashing import compute_hash, normalize_newlines
from promptverse.placeholders import find_placeholders
from promptverse.promptdoc import PromptInfo, parse_prompt_info
from promptverse.store import PROMPT_FILE, VERSION_SUFFIX, PromptState

CONFLICT_MARKER = "<<<<<<<"


class Severity(StrEnum):
    """How serious a problem is."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Problem:
    """One thing validate found wrong.

    Attributes:
        prompt: The prompt it belongs to, or None for a problem in the config file.
        code: The stable code, such as ``E_SEAL_MISMATCH``.
        severity: Whether it is an error or a warning.
        path: The file it concerns, relative to the prompts directory.
        message: What is wrong, without the path.
    """

    prompt: str | None
    code: ErrorCode | WarningCode
    severity: Severity
    path: str
    message: str


def format_problem(problem: Problem) -> str:
    """Write a problem as one line of text.

    Args:
        problem: The problem to show.

    Returns:
        A line such as ``error[E_ROOT_COUNT] onboarding: no root version``.
    """
    return f"{problem.severity}[{problem.code}] {problem.path}: {problem.message}"


def has_failures(problems: Iterable[Problem], strict: bool) -> bool:
    """Decide whether validate should exit with a failure.

    Args:
        problems: Everything that was found.
        strict: Whether warnings count as failures too.

    Returns:
        True if there is an error, or a warning when ``strict`` is set.
    """
    return any(strict or problem.severity is Severity.ERROR for problem in problems)


def problem_to_json(problem: Problem) -> dict[str, str | None]:
    """Turn a problem into the mapping used by ``--json``.

    Args:
        problem: The problem to convert.

    Returns:
        The keys ``prompt``, ``code``, ``severity``, ``path`` and ``message``.
    """
    return {
        "prompt": problem.prompt,
        "code": problem.code.value,
        "severity": problem.severity.value,
        "path": problem.path,
        "message": problem.message,
    }


def report_to_json(problems: list[Problem], strict: bool) -> dict[str, object]:
    """Build the whole ``--json`` report.

    Args:
        problems: Everything that was found.
        strict: Whether warnings count as failures.

    Returns:
        ``ok`` is true when the command exits 0, and ``problems`` lists each one.
    """
    return {
        "ok": not has_failures(problems, strict),
        "problems": [problem_to_json(problem) for problem in problems],
    }


def _problem(
    prompt: str,
    code: ErrorCode | WarningCode,
    severity: Severity,
    file: str | None,
    message: str,
) -> Problem:
    """Build a problem for a prompt, or for one file inside it.

    Args:
        prompt: The prompt name.
        code: The problem code.
        severity: Error or warning.
        file: The file name inside the prompt directory, or None for the prompt.
        message: What is wrong.

    Returns:
        The problem, with its path relative to the prompts directory.
    """
    path = prompt if file is None else f"{prompt}/{file}"
    return Problem(prompt, code, severity, path, message)


def check_files(state: PromptState) -> list[Problem]:
    """Report files that failed to load, look wrong, or do not belong.

    Args:
        state: The prompt as read from disk.

    Returns:
        Load errors first, then look-alike version names, leftover temp files and
        stray files.
    """
    problems = [
        _problem(
            state.name,
            item.error.code,
            Severity.ERROR,
            item.file,
            item.error.message.removeprefix(f"{item.file}: "),
        )
        for item in state.errors
    ]
    problems.extend(
        _problem(
            state.name,
            ErrorCode.BAD_VERSION_ID,
            Severity.ERROR,
            name,
            "the name looks like a version ID but is not a valid UTC date and time",
        )
        for name in state.bad_version_files
    )
    problems.extend(
        _problem(
            state.name,
            WarningCode.STALE_TEMP,
            Severity.WARNING,
            name,
            "left over from an interrupted write, check it before deleting",
        )
        for name in state.stale_files
    )
    problems.extend(
        _problem(
            state.name,
            WarningCode.STRAY_FILE,
            Severity.WARNING,
            name,
            "not a file promptverse uses",
        )
        for name in state.stray_files
    )
    return problems


def check_tree(state: PromptState) -> list[Problem]:
    """Check that the versions form one tree: one root, real parents, no cycles.

    Args:
        state: The prompt as read from disk.

    Returns:
        Root count problems, then missing parents in ID order, then a cycle.
    """
    graph = build_graph(state.versions.values())
    root_ids = roots(graph)
    problems: list[Problem] = []
    if len(root_ids) != 1:
        found = (
            "no root version"
            if not root_ids
            else f"{len(root_ids)} roots: {', '.join(root_ids)}"
        )
        problems.append(
            _problem(
                state.name,
                ErrorCode.ROOT_COUNT,
                Severity.ERROR,
                None,
                f"{found}, expected exactly one",
            )
        )
    for version_id in sorted(state.versions):
        parent = state.versions[version_id].parent
        if parent is not None and parent not in state.versions:
            problems.append(
                _problem(
                    state.name,
                    ErrorCode.PARENT_MISSING,
                    Severity.ERROR,
                    f"{version_id}.md",
                    f"parent {parent} does not exist",
                )
            )
    cycle = find_cycle(graph)
    if cycle is not None:
        message = f"parent links form a cycle: {', '.join(cycle)}"
        problems.append(
            _problem(state.name, ErrorCode.CYCLE, Severity.ERROR, None, message)
        )
    return problems


def _unreadable_versions(state: PromptState) -> set[str]:
    """List the versions whose file exists but could not be loaded.

    Args:
        state: The prompt as read from disk.

    Returns:
        Their IDs. Each one already has its own error in the report.
    """
    return {
        item.file.removesuffix(VERSION_SUFFIX)
        for item in state.errors
        if item.file.endswith(VERSION_SUFFIX) and item.file != PROMPT_FILE
    }


def check_active(state: PromptState) -> list[Problem]:
    """Check the VERSION pointer.

    Args:
        state: The prompt as read from disk.

    Returns:
        A warning if nothing is active, an error if the pointer holds merge conflict
        markers, names a version that does not exist or names a draft. A version
        whose file failed to load is not reported again, its load error says why.
    """
    if state.active is None:
        return [
            _problem(
                state.name,
                WarningCode.NO_ACTIVE,
                Severity.WARNING,
                "VERSION",
                "no version is active, run: prompt upgrade",
            )
        ]
    if CONFLICT_MARKER in state.active:
        message = (
            "it holds merge conflict markers, keep one version ID and remove the rest"
        )
        return [
            _problem(state.name, ErrorCode.FIELD, Severity.ERROR, "VERSION", message)
        ]
    active = state.versions.get(state.active)
    if active is None:
        if state.active in _unreadable_versions(state):
            return []
        message = f"it names {state.active}, which does not exist"
        return [
            _problem(
                state.name, ErrorCode.ACTIVE_MISSING, Severity.ERROR, "VERSION", message
            )
        ]
    if not active.is_sealed:
        message = f"the active version {active.id} is a draft"
        return [
            _problem(
                state.name,
                ErrorCode.ACTIVE_UNSEALED,
                Severity.ERROR,
                "VERSION",
                message,
            )
        ]
    return []


def check_seals(state: PromptState) -> list[Problem]:
    """Check that every sealed version still matches its hash.

    Args:
        state: The prompt as read from disk.

    Returns:
        One error per sealed version whose body or config changed after sealing,
        in version ID order.
    """
    problems: list[Problem] = []
    for version_id in sorted(state.versions):
        version = state.versions[version_id]
        if version.sha256 is None:
            continue
        actual = compute_hash(version.body, version.config)
        if actual != version.sha256:
            message = (
                "body or config changed after sealing "
                f"(stored {version.sha256[:12]}, content gives {actual[:12]})"
            )
            problems.append(
                _problem(
                    state.name,
                    ErrorCode.SEAL_MISMATCH,
                    Severity.ERROR,
                    f"{version_id}.md",
                    message,
                )
            )
    return problems


def check_tags(state: PromptState) -> list[Problem]:
    """Check that every tag points at a version, ideally a sealed one.

    Args:
        state: The prompt as read from disk.

    Returns:
        An error for a tag whose version does not exist and a warning for one
        that points at a draft, in tag order.
    """
    problems: list[Problem] = []
    for tag in sorted(state.tags):
        version = state.versions.get(state.tags[tag])
        if version is None:
            message = f"tag '{tag}' points at {state.tags[tag]}, which does not exist"
            problems.append(
                _problem(
                    state.name, ErrorCode.TAG_MISSING, Severity.ERROR, "TAGS", message
                )
            )
        elif not version.is_sealed:
            message = f"tag '{tag}' points at the draft {version.id}"
            problems.append(
                _problem(
                    state.name, WarningCode.TAG_DRAFT, Severity.WARNING, "TAGS", message
                )
            )
    return problems


def check_unedited_drafts(state: PromptState) -> list[Problem]:
    """Find drafts that are still an exact copy of their parent.

    Args:
        state: The prompt as read from disk.

    Returns:
        A warning for each draft whose body and config equal its parent's, in ID
        order. The root has no parent, so it is never reported.
    """
    problems: list[Problem] = []
    for version_id in sorted(state.versions):
        version = state.versions[version_id]
        parent = state.versions.get(version.parent) if version.parent else None
        same_text = parent is not None and version.body == parent.body
        same_config = parent is not None and (version.config or {}) == (
            parent.config or {}
        )
        if not version.is_sealed and same_text and same_config:
            message = (
                "body and config are identical to the parent, edit it before upgrading"
            )
            problems.append(
                _problem(
                    state.name,
                    WarningCode.UNEDITED_COPY,
                    Severity.WARNING,
                    f"{version_id}.md",
                    message,
                )
            )
    return problems


def check_id_order(state: PromptState) -> list[Problem]:
    """Find versions whose ID is not later than their parent's.

    Args:
        state: The prompt as read from disk.

    Returns:
        A warning for each such version in ID order, which usually means a clock
        that ran backwards or a hand-edited ID.
    """
    problems: list[Problem] = []
    for version_id in sorted(state.versions):
        parent = state.versions[version_id].parent
        if parent is not None and parent in state.versions and version_id <= parent:
            message = f"its ID is not later than its parent {parent}"
            problems.append(
                _problem(
                    state.name,
                    WarningCode.ID_ORDER,
                    Severity.WARNING,
                    f"{version_id}.md",
                    message,
                )
            )
    return problems


def check_unknown_keys(state: PromptState) -> list[Problem]:
    """Report front matter keys on versions that the tool does not know.

    Args:
        state: The prompt as read from disk.

    Returns:
        A warning per unknown key, in version ID order and then file order.
    """
    return [
        _problem(
            state.name,
            WarningCode.UNKNOWN_KEY,
            Severity.WARNING,
            f"{version_id}.md",
            f"unknown key '{key}'",
        )
        for version_id in sorted(state.versions)
        for key in state.versions[version_id].extra
    ]


def _check_inputs(state: PromptState, info: PromptInfo) -> list[Problem]:
    """Compare the placeholders of the active body with the declared inputs.

    Nothing is reported when no version is active or PROMPT.md declares no inputs,
    because there is nothing to compare.

    Args:
        state: The prompt as read from disk.
        info: The parsed front matter of PROMPT.md.

    Returns:
        A warning for each placeholder the inputs do not list, in order of first
        use, then one for each declared input the body does not use.
    """
    active = state.versions.get(state.active) if state.active else None
    if active is None or not info.inputs:
        return []
    declared = [item.name for item in info.inputs]
    used = find_placeholders(active.body)
    problems = [
        _problem(
            state.name,
            WarningCode.UNDECLARED_INPUT,
            Severity.WARNING,
            PROMPT_FILE,
            f"the active version {active.id} uses the placeholder '{name}', "
            "which is not listed under inputs",
        )
        for name in used
        if name not in declared
    ]
    problems.extend(
        _problem(
            state.name,
            WarningCode.UNUSED_INPUT,
            Severity.WARNING,
            PROMPT_FILE,
            f"input '{name}' is not used by the active version {active.id}",
        )
        for name in declared
        if name not in used
    )
    return problems


def _check_changelog(state: PromptState, text: str) -> list[Problem]:
    """Check the changelog region of PROMPT.md against the version files.

    Args:
        state: The prompt as read from disk.
        text: The text of PROMPT.md, whose front matter is known to be valid.

    Returns:
        A warning if the markers are missing or repeated, or if the region differs
        from what ``prompt sync`` would write. The second check is skipped while a
        version file cannot be loaded, because the expected text is not known.
    """
    updated = update_changelog(text, state.versions.values(), PROMPT_FILE)
    if updated is None:
        message = "the changelog markers are missing or not used exactly once"
        return [
            _problem(
                state.name,
                WarningCode.CHANGELOG_MARKERS,
                Severity.WARNING,
                PROMPT_FILE,
                message,
            )
        ]
    if updated != normalize_newlines(text) and not _unreadable_versions(state):
        message = "the changelog is out of date, run: prompt sync"
        return [
            _problem(
                state.name,
                WarningCode.CHANGELOG_STALE,
                Severity.WARNING,
                PROMPT_FILE,
                message,
            )
        ]
    return []


def check_prompt_md(state: PromptState) -> list[Problem]:
    """Check that PROMPT.md exists and that its front matter is sound.

    A broken front matter stops the other PROMPT.md checks, which need it.

    Args:
        state: The prompt as read from disk.

    Returns:
        ``E_PROMPT_MD_MISSING`` if the file is absent, the front matter or field
        error if there is one, otherwise the warnings for unknown keys, the
        changelog and the inputs.
    """
    if state.prompt_md is None:
        if any(item.file == PROMPT_FILE for item in state.errors):
            return []
        message = "the file is missing, every prompt needs a PROMPT.md"
        return [
            _problem(
                state.name,
                ErrorCode.PROMPT_MD_MISSING,
                Severity.ERROR,
                PROMPT_FILE,
                message,
            )
        ]
    try:
        info = parse_prompt_info(state.prompt_md, PROMPT_FILE)
    except PromptverseError as err:
        message = err.message.removeprefix(f"{PROMPT_FILE}: ")
        return [_problem(state.name, err.code, Severity.ERROR, PROMPT_FILE, message)]
    problems = [
        _problem(
            state.name,
            WarningCode.UNKNOWN_KEY,
            Severity.WARNING,
            PROMPT_FILE,
            f"unknown key '{key}'",
        )
        for key in info.unknown_keys
    ]
    problems.extend(_check_changelog(state, state.prompt_md))
    problems.extend(_check_inputs(state, info))
    return problems


def validate_prompt(state: PromptState) -> list[Problem]:
    """Run every check on one prompt.

    Args:
        state: The prompt as read from disk.

    Returns:
        All problems, grouped by check in a fixed order: files, tree, VERSION,
        seals, tags, unedited drafts, ID order, unknown keys, then PROMPT.md.
    """
    checks = (
        check_files,
        check_tree,
        check_active,
        check_seals,
        check_tags,
        check_unedited_drafts,
        check_id_order,
        check_unknown_keys,
        check_prompt_md,
    )
    return [problem for check in checks for problem in check(state)]


def validate_config(config: Config) -> list[Problem]:
    """Report unknown keys in the config file.

    Args:
        config: The loaded configuration.

    Returns:
        A warning for each unknown key, in file order.
    """
    return [
        Problem(
            None,
            WarningCode.UNKNOWN_KEY,
            Severity.WARNING,
            config.path.name,
            f"unknown key '{key}'",
        )
        for key in config.unknown_keys
    ]


def validate_project(config: Config, states: Sequence[PromptState]) -> list[Problem]:
    """Validate the config and every prompt.

    Args:
        config: The loaded configuration.
        states: The prompts, in the order they should be reported.

    Returns:
        Config problems first, then each prompt's problems in the order given.
    """
    problems = validate_config(config)
    for state in states:
        problems.extend(validate_prompt(state))
    return problems
