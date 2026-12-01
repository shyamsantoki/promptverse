"""Finding, reading and checking the project configuration."""

import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.model import ROOT_TYPE, TYPE_PATTERN

SUPPORTED_FORMAT_VERSION = 1
DEFAULT_TYPES = ("fix", "feature", "refactor", "chore")
DEFAULT_TYPE = "fix"
KNOWN_KEYS = ("format_version", "dir", "types", "default_type")
CONFIG_FILE = "prompts.toml"
PYPROJECT_FILE = "pyproject.toml"
CONFIG_ENV = "PROMPTVERSE_CONFIG"
TOOL_TABLE = "[tool.promptverse]"


@dataclass(frozen=True)
class Config:
    """The settings of one promptverse project.

    Attributes:
        path: The file the settings were read from.
        format_version: The on-disk format version the project uses.
        prompts_dir: The prompts directory, already joined to the project root.
        types: The values ``--type`` may take, never including ``initial``.
        default_type: The type ``update`` uses when ``--type`` is omitted.
        unknown_keys: Unknown keys in file order, for validate to warn about.
    """

    path: Path
    format_version: int
    prompts_dir: Path
    types: tuple[str, ...]
    default_type: str
    unknown_keys: tuple[str, ...] = ()

    @property
    def root(self) -> Path:
        """The project root: the folder that holds the config file."""
        return self.path.parent


def config_label(path: Path) -> str:
    """Name a config file for error messages.

    Args:
        path: The config file.

    Returns:
        The file name, with the table name added for ``pyproject.toml``.
    """
    return f"{path.name} {TOOL_TABLE}" if path.name == PYPROJECT_FILE else path.name


def _key_error(label: str, key: str, problem: str) -> PromptverseError:
    """Build the error for a config key with a missing or wrong value.

    Args:
        label: The config file name, used as the message prefix.
        key: The key name.
        problem: What is wrong, as a phrase that follows the key name.

    Returns:
        An ``E_FIELD`` error ready to be raised.
    """
    return PromptverseError(ErrorCode.FIELD, f"{label}: key '{key}' {problem}")


def _read_format_version(data: Mapping[str, object], label: str) -> int:
    """Read the required ``format_version`` key.

    Args:
        data: The config table.
        label: The config file name, used in error messages.

    Returns:
        The version number.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is missing, not an integer or
            below 1, or ``E_FORMAT_TOO_NEW`` if this tool is too old to read it.
    """
    if "format_version" not in data:
        raise _key_error(label, "format_version", "is required")
    value = data["format_version"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise _key_error(label, "format_version", "must be an integer")
    if value < 1:
        raise _key_error(label, "format_version", "must be 1 or higher")
    if value > SUPPORTED_FORMAT_VERSION:
        raise PromptverseError(
            ErrorCode.FORMAT_TOO_NEW,
            f"{label}: format_version {value} is newer than this promptverse "
            f"supports ({SUPPORTED_FORMAT_VERSION})",
            ["upgrade promptverse-py"],
        )
    return value


def _fold_parts(relative: PurePath) -> list[str] | None:
    """Fold ``.`` and ``..`` parts out of a relative path, using its text only.

    Args:
        relative: A relative path.

    Returns:
        The remaining parts, or None if a ``..`` climbs above the start.
    """
    parts: list[str] = []
    for part in relative.parts:
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return parts


def is_anchored(path: PurePath) -> bool:
    """Tell whether a path starts at a drive or at a root.

    ``is_absolute`` is not enough on Windows, where ``/etc`` has a root but no drive
    and so counts as relative. Joined to a project folder it would land on the root
    of that folder's drive.

    Args:
        path: The path to look at.

    Returns:
        True if it names a drive or a root, which is never inside a project.
    """
    return bool(path.drive or path.root)


def resolve_dir(value: str, root: Path, label: str) -> Path:
    """Join a ``dir`` value to the project root and keep it inside.

    The check looks at the text of the path only, so ``a/../b`` is fine and
    ``../x`` is not. Symlinks are handled later, when files are opened.

    Args:
        value: The path as written in the config or on the command line.
        root: The folder that holds the config file.
        label: The config file name, used in error messages.

    Returns:
        The prompts directory, with ``.`` and ``..`` parts folded away.

    Raises:
        PromptverseError: With ``E_DIR_OUTSIDE_PROJECT`` if the path is anchored at a
            drive or a root, or climbs out of the project.
    """
    relative = PurePath(value)
    parts = None if is_anchored(relative) else _fold_parts(relative)
    if parts is None:
        raise PromptverseError(
            ErrorCode.DIR_OUTSIDE_PROJECT,
            f"{label}: dir '{value}' is outside the project",
            ["use a relative path inside the folder that holds the config file"],
        )
    return root.joinpath(*parts)


def _read_dir(data: Mapping[str, object], root: Path, label: str) -> Path:
    """Read the required ``dir`` key and join it to the project root.

    Args:
        data: The config table.
        root: The folder that holds the config file.
        label: The config file name, used in error messages.

    Returns:
        The prompts directory.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is missing, not text or empty, or
            ``E_DIR_OUTSIDE_PROJECT`` if it is absolute or climbs out of the root.
    """
    if "dir" not in data:
        raise _key_error(label, "dir", "is required")
    value = data["dir"]
    if not isinstance(value, str) or not value.strip():
        raise _key_error(label, "dir", "must be a non-empty path")
    return resolve_dir(value, root, label)


def _read_types(data: Mapping[str, object], label: str) -> tuple[str, ...]:
    """Read the optional ``types`` key.

    Args:
        data: The config table.
        label: The config file name, used in error messages.

    Returns:
        The allowed types, or the defaults when the key is absent.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not a list of valid type names
            or if it contains ``initial``, which is reserved for roots.
    """
    if "types" not in data:
        return DEFAULT_TYPES
    value = data["types"]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _key_error(label, "types", "must be a list of text values")
    for item in value:
        if item == ROOT_TYPE:
            raise _key_error(
                label,
                "types",
                f"must not contain '{ROOT_TYPE}', it is reserved for roots",
            )
        if not TYPE_PATTERN.fullmatch(item):
            raise _key_error(label, "types", f"has an invalid type '{item}'")
    return tuple(value)


def _read_default_type(
    data: Mapping[str, object], types: tuple[str, ...], label: str
) -> str:
    """Read the optional ``default_type`` key.

    Args:
        data: The config table.
        types: The allowed types.
        label: The config file name, used in error messages.

    Returns:
        The default type, or ``fix`` when the key is absent.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not text or not one of the types.
    """
    value = data.get("default_type", DEFAULT_TYPE)
    if not isinstance(value, str):
        raise _key_error(label, "default_type", "must be text")
    if value not in types:
        raise PromptverseError(
            ErrorCode.FIELD,
            f"{label}: key 'default_type' is '{value}', which is not in types",
            [f"types are: {', '.join(types)}", "set default_type to one of them"],
        )
    return value


def parse_config(data: Mapping[str, object], path: Path) -> Config:
    """Check a parsed config table and build a Config.

    Args:
        data: The keys of ``prompts.toml``, or of the ``[tool.promptverse]`` table.
        path: The file the keys came from.

    Returns:
        The validated settings.

    Raises:
        PromptverseError: If a key is missing or has a wrong value.
    """
    label = config_label(path)
    types = _read_types(data, label)
    return Config(
        path=path,
        format_version=_read_format_version(data, label),
        prompts_dir=_read_dir(data, path.parent, label),
        types=types,
        default_type=_read_default_type(data, types, label),
        unknown_keys=tuple(key for key in data if key not in KNOWN_KEYS),
    )


def read_toml(path: Path) -> dict[str, object]:
    """Read and parse a TOML file.

    A leading byte order mark is accepted, because some editors add one.

    Args:
        path: The file to read.

    Returns:
        The parsed table.

    Raises:
        PromptverseError: With ``E_NO_CONFIG`` if the file cannot be read, or
            ``E_FIELD`` if it is not valid TOML.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as err:
        raise PromptverseError(
            ErrorCode.NO_CONFIG, f"cannot read {path}: {err.strerror}"
        ) from err
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise PromptverseError(
            ErrorCode.FIELD, f"{path.name}: not valid TOML ({err})"
        ) from err


def tool_table(data: Mapping[str, object]) -> Mapping[str, object] | None:
    """Pick the ``[tool.promptverse]`` table out of a parsed ``pyproject.toml``.

    Args:
        data: The parsed file.

    Returns:
        The table, or None if the file has no such table.
    """
    tool = data.get("tool")
    table = tool.get("promptverse") if isinstance(tool, dict) else None
    return table if isinstance(table, dict) else None


def load_config(path: Path) -> Config:
    """Read a config file and check it.

    ``pyproject.toml`` is read through its ``[tool.promptverse]`` table, with the
    same keys as ``prompts.toml``.

    Args:
        path: The config file.

    Returns:
        The validated settings.

    Raises:
        PromptverseError: If the file cannot be read, is not valid TOML, has no
            table to read, or has a missing or wrong key.
    """
    data = read_toml(path)
    if path.name != PYPROJECT_FILE:
        return parse_config(data, path)
    table = tool_table(data)
    if table is None:
        raise PromptverseError(
            ErrorCode.NO_CONFIG, f"{path.name} has no {TOOL_TABLE} table"
        )
    return parse_config(table, path)


def _explicit_config(start: Path, given: Path | str) -> Path:
    """Resolve a config path the user named, which must be a file.

    Args:
        start: The folder a relative path is taken from.
        given: The path from ``--config`` or ``PROMPTVERSE_CONFIG``.

    Returns:
        The path to the config file.

    Raises:
        PromptverseError: With ``E_NO_CONFIG`` if it is not a file.
    """
    path = start / given
    if not path.is_file():
        raise PromptverseError(ErrorCode.NO_CONFIG, f"config file not found: {path}")
    return path


def _config_in(directory: Path) -> Path | None:
    """Look for a config file in one folder.

    Args:
        directory: The folder to check.

    Returns:
        ``prompts.toml`` if it exists, else ``pyproject.toml`` if it has a
        ``[tool.promptverse]`` table, else None.

    Raises:
        PromptverseError: If a ``pyproject.toml`` is there but is not valid TOML.
    """
    plain = directory / CONFIG_FILE
    if plain.is_file():
        return plain
    pyproject = directory / PYPROJECT_FILE
    if pyproject.is_file() and tool_table(read_toml(pyproject)) is not None:
        return pyproject
    return None


def find_config(start: Path, explicit: Path | None, environ: Mapping[str, str]) -> Path:
    """Locate the config file for this run.

    The order is the ``--config`` path, then ``PROMPTVERSE_CONFIG``, then a walk
    from ``start`` up to the filesystem root. The first match wins.

    Args:
        start: The current directory.
        explicit: The path from ``--config``, if given.
        environ: The environment variables, normally ``os.environ``.

    Returns:
        The path to the config file.

    Raises:
        PromptverseError: With ``E_NO_CONFIG`` if nothing is found, suggesting
            ``prompt init``.
    """
    start = start.absolute()
    if explicit is not None:
        return _explicit_config(start, explicit)
    from_env = environ.get(CONFIG_ENV)
    if from_env:
        return _explicit_config(start, from_env)
    for directory in (start, *start.parents):
        found = _config_in(directory)
        if found is not None:
            return found
    raise PromptverseError(
        ErrorCode.NO_CONFIG,
        f"no {CONFIG_FILE} found in {start} or any parent folder",
        ["run: prompt init"],
    )


def render_config(directory: str) -> str:
    """Write the text of a new ``prompts.toml``.

    The file comes from a fixed template, so no TOML writer is needed. Strings are
    escaped with JSON rules, which TOML basic strings accept.

    Args:
        directory: The prompts directory as it should appear in the file.

    Returns:
        The file text with ``format_version``, ``dir``, ``types`` and ``default_type``.
    """
    types = ", ".join(json.dumps(name) for name in DEFAULT_TYPES)
    return (
        f"format_version = {SUPPORTED_FORMAT_VERSION}\n"
        f"dir = {json.dumps(directory, ensure_ascii=False)}\n"
        f"types = [{types}]\n"
        f"default_type = {json.dumps(DEFAULT_TYPE)}\n"
    )
