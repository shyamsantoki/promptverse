"""Tests for error codes and the promptverse exception type."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning


@pytest.mark.parametrize("code", list(ErrorCode))
def test_error_code_value_is_the_member_name_with_prefix(code: ErrorCode) -> None:
    """Each value is ``E_`` plus the member name, which catches typos."""
    assert code.value == f"E_{code.name}"


def test_error_code_formats_as_its_value() -> None:
    """An ErrorCode prints as plain text, as used in ``error[CODE]``."""
    assert f"{ErrorCode.NO_CONFIG}" == "E_NO_CONFIG"


def test_error_message_is_the_exception_text() -> None:
    """``str(error)`` returns the message, so tracebacks stay readable."""
    error = PromptverseError(ErrorCode.NO_CONFIG, "no prompts.toml found")

    assert str(error) == "no prompts.toml found"


def test_error_keeps_code_message_and_hints() -> None:
    """The constructor arguments are available as attributes."""
    error = PromptverseError(ErrorCode.BAD_NAME, "bad name", ["use lower case"])

    assert (error.code, error.message, error.hints) == (
        ErrorCode.BAD_NAME,
        "bad name",
        ("use lower case",),
    )


def test_render_without_hints_is_one_line() -> None:
    """An error with no hints renders as the single ``error[CODE]`` line."""
    error = PromptverseError(ErrorCode.AT_ROOT, "already at root")

    assert error.render() == "error[E_AT_ROOT]: already at root"


def test_render_puts_each_hint_on_its_own_indented_line() -> None:
    """Hints follow the first line, indented and prefixed with ``hint:``."""
    error = PromptverseError(
        ErrorCode.NO_ACTIVE,
        "nothing is active",
        ["pass --version PARENT", "or run prompt upgrade"],
    )

    assert error.render() == (
        "error[E_NO_ACTIVE]: nothing is active\n"
        "  hint: pass --version PARENT\n"
        "  hint: or run prompt upgrade"
    )


@pytest.mark.parametrize("code", list(WarningCode))
def test_warning_code_value_is_the_member_name_with_prefix(code: WarningCode) -> None:
    """Each value is ``W_`` plus the member name, which catches typos."""
    assert code.value == f"W_{code.name}"


def test_warning_codes_do_not_overlap_with_error_codes() -> None:
    """A code is either an error or a warning, never both."""
    assert {c.value for c in WarningCode}.isdisjoint({c.value for c in ErrorCode})


def test_format_warning_mirrors_the_error_line() -> None:
    """A warning is printed as warning[CODE]: message."""
    assert format_warning(WarningCode.NO_ACTIVE, "nothing is active") == (
        "warning[W_NO_ACTIVE]: nothing is active"
    )
