"""Finding, reading and checking the project configuration."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from promptverse.errors import ErrorCode, PromptverseError

SUPPORTED_FORMAT_VERSION = 1
PYPROJECT_FILE = "pyproject.toml"
TOOL_TABLE = "[tool.promptverse]"


@dataclass(frozen=True)
class Config:
    """The settings of one promptverse project.

    Attributes:
        path: The file the settings were read from.
        format_version: The on-disk format version the project uses.
    """

    path: Path
    format_version: int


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
            ["upgrade promptverse"],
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
    return Config(path=path, format_version=_read_format_version(data, label))
