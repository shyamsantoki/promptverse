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


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("prompts", "/project/prompts"),
        ("src/prompts", "/project/src/prompts"),
        ("./prompts", "/project/prompts"),
        ("a/../b", "/project/b"),
        ("a/./b/", "/project/a/b"),
        ("a/b/..", "/project/a"),
        ("..prompts", "/project/..prompts"),
    ],
)
def test_parse_config_joins_dir_to_the_folder_holding_the_config(
    value: str, expected: str
) -> None:
    """The directory is relative to the config file, with dots folded away."""
    assert parse_config(valid(dir=value), CONFIG_PATH).prompts_dir == Path(expected)


def test_root_is_the_folder_holding_the_config_file() -> None:
    """Paths in the project are built from this folder."""
    assert parse_config(valid(), CONFIG_PATH).root == Path("/project")


@pytest.mark.parametrize(
    "value", ["/etc", "/project/prompts", "..", "../x", "a/../../x", "../../x"]
)
def test_parse_config_rejects_a_dir_outside_the_project(value: str) -> None:
    """Absolute paths and paths that climb out of the root are refused."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(dir=value), CONFIG_PATH)

    assert caught.value.code is ErrorCode.DIR_OUTSIDE_PROJECT
    assert caught.value.message == f"prompts.toml: dir '{value}' is outside the project"


@pytest.mark.parametrize("value", ["", "   ", 5, ["a"], None])
def test_parse_config_rejects_a_dir_that_is_not_a_path(value: object) -> None:
    """An empty or non-text dir raises E_FIELD."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(dir=value), CONFIG_PATH)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == "prompts.toml: key 'dir' must be a non-empty path"


def test_parse_config_requires_dir() -> None:
    """The key is mandatory."""
    with pytest.raises(PromptverseError) as caught:
        parse_config({"format_version": 1}, CONFIG_PATH)

    assert caught.value.message == "prompts.toml: key 'dir' is required"


def test_parse_config_defaults_types_and_default_type() -> None:
    """Without the keys, the spec's four types and ``fix`` apply."""
    config = parse_config(valid(), CONFIG_PATH)

    assert config.types == ("fix", "feature", "refactor", "chore")
    assert config.default_type == "fix"


def test_parse_config_reads_custom_types_and_default() -> None:
    """Both keys can be set."""
    config = parse_config(
        valid(types=["bug", "tweak"], default_type="tweak"), CONFIG_PATH
    )

    assert (config.types, config.default_type) == (("bug", "tweak"), "tweak")


@pytest.mark.parametrize(
    ("types", "problem"),
    [
        ("fix", "must be a list of text values"),
        ([1, 2], "must be a list of text values"),
        (["fix", None], "must be a list of text values"),
        (["initial", "fix"], "must not contain 'initial', it is reserved for roots"),
        (["Fix"], "has an invalid type 'Fix'"),
        (["1fix"], "has an invalid type '1fix'"),
        (["a" * 25], f"has an invalid type '{'a' * 25}'"),
        ([""], "has an invalid type ''"),
    ],
)
def test_parse_config_rejects_bad_types(types: object, problem: str) -> None:
    """Wrong shapes, bad names and the reserved ``initial`` raise E_FIELD."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(types=types, default_type="x"), CONFIG_PATH)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == f"prompts.toml: key 'types' {problem}"


def test_parse_config_rejects_a_default_type_that_is_not_allowed() -> None:
    """The default must be one of the types, and the error lists them."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(types=["bug"], default_type="fix"), CONFIG_PATH)

    assert (
        caught.value.message
        == "prompts.toml: key 'default_type' is 'fix', which is not in types"
    )
    assert caught.value.hints == ("types are: bug", "set default_type to one of them")


def test_parse_config_rejects_the_implicit_default_when_types_leave_it_out() -> None:
    """Setting types without ``fix`` needs an explicit default_type."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(types=["bug"]), CONFIG_PATH)

    assert "'default_type' is 'fix'" in caught.value.message


def test_parse_config_rejects_a_default_type_that_is_not_text() -> None:
    """A number is the wrong type."""
    with pytest.raises(PromptverseError) as caught:
        parse_config(valid(default_type=1), CONFIG_PATH)

    assert caught.value.message == "prompts.toml: key 'default_type' must be text"


def test_parse_config_has_no_unknown_keys_for_a_plain_config() -> None:
    """Known keys are never reported."""
    config = parse_config(valid(types=["fix"], default_type="fix"), CONFIG_PATH)

    assert config.unknown_keys == ()


def test_parse_config_keeps_unknown_keys_in_file_order() -> None:
    """They are kept, not rejected, so validate can warn about them."""
    config = parse_config(valid(zebra=1, owner="ana"), CONFIG_PATH)

    assert config.unknown_keys == ("zebra", "owner")
