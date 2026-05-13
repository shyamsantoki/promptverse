"""Tests for the validate checks."""

import pytest

from promptverse.errors import ErrorCode, WarningCode
from promptverse.validate import (
    Problem,
    Severity,
    format_problem,
    has_failures,
    problem_to_json,
    report_to_json,
)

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


def test_problem_to_json_uses_plain_strings() -> None:
    """Codes and severities are written as their text, ready for json.dumps."""
    assert problem_to_json(WARNING) == {
        "prompt": "onboarding",
        "code": "W_NO_ACTIVE",
        "severity": "warning",
        "path": "onboarding/VERSION",
        "message": "nothing is active",
    }


def test_problem_to_json_keeps_a_missing_prompt_as_null() -> None:
    """A problem in the config file belongs to no prompt."""
    problem = Problem(
        None, WarningCode.UNKNOWN_KEY, Severity.WARNING, "prompts.toml", "x"
    )

    assert problem_to_json(problem)["prompt"] is None


def test_report_to_json_is_ok_when_there_are_only_warnings() -> None:
    """Warnings are listed but do not make the report fail."""
    report = report_to_json([WARNING], strict=False)

    assert report["ok"] is True
    assert report["problems"] == [problem_to_json(WARNING)]


def test_report_to_json_is_not_ok_for_a_warning_in_strict_mode() -> None:
    """--strict turns the same warning into a failure."""
    assert report_to_json([WARNING], strict=True)["ok"] is False


def test_report_to_json_is_ok_and_empty_for_a_clean_project() -> None:
    """No problems is a pass."""
    assert report_to_json([], strict=False) == {"ok": True, "problems": []}
