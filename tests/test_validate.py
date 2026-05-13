"""Tests for the validate checks."""

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from promptverse.errors import ErrorCode, PromptverseError, WarningCode
from promptverse.model import Version
from promptverse.store import LoadProblem, PromptState
from promptverse.validate import (
    Problem,
    Severity,
    check_files,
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


def codes(problems: list[Problem]) -> list[str]:
    """List the codes of some problems, as text."""
    return [problem.code.value for problem in problems]


def test_check_files_is_empty_for_a_clean_directory() -> None:
    """Nothing wrong with the files means nothing to report."""
    assert check_files(make_state()) == []


def test_check_files_reports_a_load_error_with_its_file_as_the_path() -> None:
    """The error keeps its code, and the file name moves from message to path."""
    error = PromptverseError(
        ErrorCode.FIELD, "20251130T190234Z.md: missing required field: type"
    )
    state = make_state(errors=[LoadProblem("20251130T190234Z.md", error)])

    assert check_files(state) == [
        Problem(
            "onboarding",
            ErrorCode.FIELD,
            Severity.ERROR,
            "onboarding/20251130T190234Z.md",
            "missing required field: type",
        )
    ]


def test_check_files_keeps_the_line_number_of_a_tags_error() -> None:
    """A TAGS message starts with the line, so it is kept whole."""
    error = PromptverseError(ErrorCode.TAGS_FORMAT, "TAGS:2: tag 'prod' appears twice")
    problem = check_files(make_state(errors=[LoadProblem("TAGS", error)]))[0]

    assert (problem.path, problem.message) == (
        "onboarding/TAGS",
        "TAGS:2: tag 'prod' appears twice",
    )


def test_check_files_reports_names_that_look_like_ids_stale_files_and_stray_files() -> (
    None
):
    """Each kind gets its own code and severity, in a fixed order."""
    state = make_state(
        bad_version_files=["20251139T190234Z.md"],
        stale_files=[".promptverse-bak-0001"],
        stray_files=["notes.txt"],
    )

    problems = check_files(state)

    assert codes(problems) == ["E_BAD_VERSION_ID", "W_STALE_TEMP", "W_STRAY_FILE"]
    assert [problem.severity for problem in problems] == [
        Severity.ERROR,
        Severity.WARNING,
        Severity.WARNING,
    ]
    assert [problem.path for problem in problems] == [
        "onboarding/20251139T190234Z.md",
        "onboarding/.promptverse-bak-0001",
        "onboarding/notes.txt",
    ]
