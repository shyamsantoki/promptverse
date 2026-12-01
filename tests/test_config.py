"""Tests for reading and checking the project configuration."""

import tomllib
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

import pytest

from promptverse.config import (
    config_label,
    find_config,
    is_anchored,
    load_config,
    parse_config,
    read_toml,
    render_config,
    tool_table,
)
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
    assert caught.value.hints == ("upgrade promptverse-py",)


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
    ("path", "anchored"),
    [
        (PurePosixPath("/etc"), True),
        (PureWindowsPath("/etc"), True),
        (PureWindowsPath("\\etc"), True),
        (PureWindowsPath("C:/x"), True),
        (PureWindowsPath("C:x"), True),
        (PureWindowsPath("//server/share/x"), True),
        (PurePosixPath("prompts"), False),
        (PureWindowsPath("a/b"), False),
        (PureWindowsPath(".."), False),
    ],
)
def test_a_path_with_a_root_or_a_drive_is_anchored_on_either_platform(
    path: PurePath, anchored: bool
) -> None:
    """On Windows /etc has no drive, so is_absolute alone would let it through."""
    assert is_anchored(path) is anchored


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


PROMPTS_TOML = (
    "format_version = 1\n"
    'dir = "src/prompts"\n'
    'types = ["fix", "chore"]\n'
    'default_type = "chore"\n'
)


def test_load_config_reads_prompts_toml(tmp_path: Path) -> None:
    """Every key comes through, with dir joined to the file's folder."""
    path = tmp_path / "prompts.toml"
    path.write_text(PROMPTS_TOML)

    config = load_config(path)

    assert (config.prompts_dir, config.types, config.default_type) == (
        tmp_path / "src" / "prompts",
        ("fix", "chore"),
        "chore",
    )


def test_load_config_reads_the_tool_table_of_pyproject(tmp_path: Path) -> None:
    """Keys under [tool.promptverse] are read, and other tables are ignored."""
    path = tmp_path / "pyproject.toml"
    path.write_text(
        '[project]\nname = "x"\n\n[tool.promptverse]\nformat_version = 1\ndir = "p"\n'
    )

    config = load_config(path)

    assert (config.prompts_dir, config.unknown_keys) == (tmp_path / "p", ())


def test_load_config_accepts_a_byte_order_mark(tmp_path: Path) -> None:
    """A BOM written by an editor does not break parsing."""
    path = tmp_path / "prompts.toml"
    path.write_bytes(b"\xef\xbb\xbf" + PROMPTS_TOML.encode())

    assert load_config(path).format_version == 1


def test_load_config_reports_a_pyproject_without_the_table(tmp_path: Path) -> None:
    """A pyproject.toml that does not mention promptverse is not a config."""
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "x"\n')

    with pytest.raises(PromptverseError) as caught:
        load_config(path)

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert caught.value.message == "pyproject.toml has no [tool.promptverse] table"


def test_load_config_reports_a_missing_file(tmp_path: Path) -> None:
    """A path that does not exist raises E_NO_CONFIG with the system reason."""
    with pytest.raises(PromptverseError) as caught:
        load_config(tmp_path / "prompts.toml")

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert caught.value.message.startswith(f"cannot read {tmp_path / 'prompts.toml'}: ")


def test_load_config_reports_invalid_toml(tmp_path: Path) -> None:
    """A syntax error names the file."""
    path = tmp_path / "prompts.toml"
    path.write_text("format_version = \n")

    with pytest.raises(PromptverseError) as caught:
        load_config(path)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message.startswith("prompts.toml: not valid TOML (")


def test_load_config_checks_the_keys_it_reads(tmp_path: Path) -> None:
    """Key errors from parse_config surface with the file name."""
    path = tmp_path / "prompts.toml"
    path.write_text("format_version = 1\n")

    with pytest.raises(PromptverseError) as caught:
        load_config(path)

    assert caught.value.message == "prompts.toml: key 'dir' is required"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"tool": {"promptverse": {"dir": "p"}}}, {"dir": "p"}),
        ({"tool": {"other": {}}}, None),
        ({"tool": "text"}, None),
        ({"tool": {"promptverse": "text"}}, None),
        ({}, None),
    ],
)
def test_tool_table_finds_only_a_real_table(
    data: dict[str, object], expected: object
) -> None:
    """Anything that is not a table under tool.promptverse counts as absent."""
    assert tool_table(data) == expected


def test_read_toml_returns_the_parsed_table(tmp_path: Path) -> None:
    """Values keep their TOML types."""
    path = tmp_path / "x.toml"
    path.write_text('a = 1\nb = ["x"]\n')

    assert read_toml(path) == {"a": 1, "b": ["x"]}


PYPROJECT_WITH_TABLE = '[tool.promptverse]\nformat_version = 1\ndir = "p"\n'


def test_find_config_uses_prompts_toml_in_the_start_folder(tmp_path: Path) -> None:
    """A config in the current folder is found."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)

    assert find_config(tmp_path, None, {}) == tmp_path / "prompts.toml"


def test_find_config_walks_up_from_a_subfolder(tmp_path: Path) -> None:
    """Running from inside the project still finds its config."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    nested = tmp_path / "src" / "pkg"
    nested.mkdir(parents=True)

    assert find_config(nested, None, {}) == tmp_path / "prompts.toml"


def test_find_config_prefers_the_nearest_folder(tmp_path: Path) -> None:
    """A config closer to the start wins over one further up."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "prompts.toml").write_text(PROMPTS_TOML)

    assert find_config(inner, None, {}) == inner / "prompts.toml"


def test_find_config_prefers_prompts_toml_over_pyproject_in_one_folder(
    tmp_path: Path,
) -> None:
    """Within a folder, prompts.toml is checked first."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    (tmp_path / "pyproject.toml").write_text(PYPROJECT_WITH_TABLE)

    assert find_config(tmp_path, None, {}) == tmp_path / "prompts.toml"


def test_find_config_accepts_a_pyproject_with_the_table(tmp_path: Path) -> None:
    """pyproject.toml counts only when it has [tool.promptverse]."""
    (tmp_path / "pyproject.toml").write_text(PYPROJECT_WITH_TABLE)

    assert find_config(tmp_path, None, {}) == tmp_path / "pyproject.toml"


def test_find_config_skips_a_pyproject_without_the_table(tmp_path: Path) -> None:
    """An unrelated pyproject.toml does not stop the search."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "pyproject.toml").write_text('[project]\nname = "x"\n')

    assert find_config(inner, None, {}) == tmp_path / "prompts.toml"


def test_find_config_reports_a_pyproject_that_is_not_valid_toml(tmp_path: Path) -> None:
    """A broken pyproject.toml on the way is an error, not silently skipped."""
    (tmp_path / "pyproject.toml").write_text("[tool\n")

    with pytest.raises(PromptverseError) as caught:
        find_config(tmp_path, None, {})

    assert caught.value.message.startswith("pyproject.toml: not valid TOML (")


def test_find_config_uses_the_explicit_path_over_the_search(tmp_path: Path) -> None:
    """--config wins, and a relative path is taken from the start folder."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    other = tmp_path / "other.toml"
    other.write_text(PROMPTS_TOML)

    assert find_config(tmp_path, Path("other.toml"), {}) == other


def test_find_config_uses_the_environment_variable(tmp_path: Path) -> None:
    """PROMPTVERSE_CONFIG replaces the search."""
    other = tmp_path / "other.toml"
    other.write_text(PROMPTS_TOML)

    assert find_config(tmp_path, None, {"PROMPTVERSE_CONFIG": str(other)}) == other


def test_find_config_prefers_the_explicit_path_over_the_environment(
    tmp_path: Path,
) -> None:
    """--config beats the environment variable."""
    first = tmp_path / "first.toml"
    first.write_text(PROMPTS_TOML)

    assert find_config(tmp_path, first, {"PROMPTVERSE_CONFIG": "missing.toml"}) == first


def test_find_config_ignores_an_empty_environment_variable(tmp_path: Path) -> None:
    """An empty value counts as unset and the search runs."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)

    assert (
        find_config(tmp_path, None, {"PROMPTVERSE_CONFIG": ""})
        == tmp_path / "prompts.toml"
    )


@pytest.mark.parametrize("use_env", [False, True])
def test_find_config_reports_an_explicit_path_that_is_not_a_file(
    tmp_path: Path, use_env: bool
) -> None:
    """A named config that does not exist is E_NO_CONFIG, never a silent search."""
    (tmp_path / "prompts.toml").write_text(PROMPTS_TOML)
    missing = tmp_path / "missing.toml"
    explicit = None if use_env else missing
    environ = {"PROMPTVERSE_CONFIG": str(missing)} if use_env else {}

    with pytest.raises(PromptverseError) as caught:
        find_config(tmp_path, explicit, environ)

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert caught.value.message == f"config file not found: {missing}"


def test_find_config_suggests_init_when_nothing_is_found(tmp_path: Path) -> None:
    """With no config anywhere above, the error points at prompt init."""
    with pytest.raises(PromptverseError) as caught:
        find_config(tmp_path, None, {})

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert (
        caught.value.message
        == f"no prompts.toml found in {tmp_path} or any parent folder"
    )
    assert caught.value.hints == ("run: prompt init",)


def test_render_config_writes_the_documented_template() -> None:
    """The file has the four keys in a fixed order."""
    assert render_config("src/prompts") == (
        "format_version = 1\n"
        'dir = "src/prompts"\n'
        'types = ["fix", "feature", "refactor", "chore"]\n'
        'default_type = "fix"\n'
    )


def test_render_config_output_loads_back_through_parse_config(tmp_path: Path) -> None:
    """What init writes is what every other command accepts."""
    path = tmp_path / "prompts.toml"
    path.write_text(render_config("src/prompts"))

    config = load_config(path)

    assert config.prompts_dir == tmp_path / "src" / "prompts"
    assert (config.types, config.default_type) == (
        ("fix", "feature", "refactor", "chore"),
        "fix",
    )


@pytest.mark.parametrize(
    "directory", ['we"ird', "back\\slash", "caf\u00e9 prompts", "tab\there"]
)
def test_render_config_escapes_characters_that_need_it(directory: str) -> None:
    """Quotes, backslashes, accents and control characters survive a TOML round trip."""
    assert tomllib.loads(render_config(directory))["dir"] == directory
