"""The checks behind the validate command: a loaded prompt becomes problems."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from promptverse.errors import ErrorCode, WarningCode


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
