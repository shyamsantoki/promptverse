"""Tests for the validate checks."""

import pytest

from promptverse.errors import ErrorCode, WarningCode
from promptverse.validate import Problem, Severity, format_problem, has_failures

ERROR = Problem(
    "onboarding", ErrorCode.ROOT_COUNT, Severity.ERROR, "onboarding", "no root version"
)
WARNING = Problem(
    "onboarding",
    WarningCode.NO_ACTIVE,
    Severity.WARNING,
    "onboarding/VERSION",
    "nothing is active",
)


def test_format_problem_writes_severity_code_path_and_message() -> None:
    """The line starts like the error output of the other commands."""
    assert format_problem(ERROR) == "error[E_ROOT_COUNT] onboarding: no root version"


def test_format_problem_marks_a_warning_as_a_warning() -> None:
    """Warnings use the same layout with their own word."""
    assert format_problem(WARNING) == (
        "warning[W_NO_ACTIVE] onboarding/VERSION: nothing is active"
    )


@pytest.mark.parametrize(
    ("problems", "strict", "expected"),
    [
        ([], False, False),
        ([], True, False),
        ([WARNING], False, False),
        ([WARNING], True, True),
        ([ERROR], False, True),
        ([ERROR], True, True),
        ([WARNING, ERROR], False, True),
    ],
)
def test_has_failures_counts_warnings_only_in_strict_mode(
    problems: list[Problem], strict: bool, expected: bool
) -> None:
    """Errors always fail, warnings fail only with --strict."""
    assert has_failures(problems, strict) is expected
