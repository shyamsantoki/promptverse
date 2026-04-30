"""Tests for reading and checking the project configuration."""

from pathlib import Path

import pytest

from promptverse.config import config_label, parse_config
from promptverse.errors import ErrorCode, PromptverseError

CONFIG_PATH = Path("/project/prompts.toml")


def valid(**changes: object) -> dict[str, object]:
    """Build a minimal valid config table, with any key replaced by keyword."""
    return {"format_version": 1, "dir": "prompts", **changes}


def test_config_label_is_the_file_name() -> None:
    """A prompts.toml error is prefixed with the bare file name."""
    assert config_label(CONFIG_PATH) == "prompts.toml"


def test_config_label_names_the_table_for_pyproject() -> None:
    """A pyproject.toml error says which table it came from."""
    assert (
        config_label(Path("/project/pyproject.toml"))
        == "pyproject.toml [tool.promptverse]"
    )


def test_parse_config_reads_the_format_version_and_path() -> None:
    """The version and the file it came from are kept."""
    config = parse_config(valid(), CONFIG_PATH)

    assert (config.format_version, config.path) == (1, CONFIG_PATH)


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("1", "must be an integer"),
        (1.0, "must be an integer"),
        (True, "must be an integer"),
        (0, "must be 1 or higher"),
        (-3, "must be 1 or higher"),
    ],
)
def test_parse_config_rejects_a_bad_format_version(value: object, problem: str) -> None:
    """A non-integer or non-positive version raises E_FIELD."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(format_version=value), CONFIG_PATH)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == f"prompts.toml: key 'format_version' {problem}"


def test_parse_config_requires_a_format_version() -> None:
    """The key is mandatory."""
    with pytest.raises(PromptverseError) as caught:
        parse_config({"dir": "prompts"}, CONFIG_PATH)

    assert caught.value.message == "prompts.toml: key 'format_version' is required"


def test_parse_config_refuses_a_format_newer_than_supported() -> None:
    """A project written by a newer tool is refused with a hint to upgrade."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(format_version=99), CONFIG_PATH)

    assert caught.value.code is ErrorCode.FORMAT_TOO_NEW
    assert caught.value.message == (
        "prompts.toml: format_version 99 is newer than this promptverse supports (1)"
    )
    assert caught.value.hints == ("upgrade promptverse",)
