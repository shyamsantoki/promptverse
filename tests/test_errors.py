"""Tests for error codes and the promptverse exception type."""

import pytest

from promptverse.errors import ErrorCode


@pytest.mark.parametrize("code", list(ErrorCode))
def test_error_code_value_is_the_member_name_with_prefix(code: ErrorCode) -> None:
    """Each value is ``E_`` plus the member name, which catches typos."""
    assert code.value == f"E_{code.name}"


def test_error_code_formats_as_its_value() -> None:
    """An ErrorCode prints as plain text, as used in ``error[CODE]``."""
    assert f"{ErrorCode.NO_CONFIG}" == "E_NO_CONFIG"
