"""Tests for the top-level ``prompt`` command group."""

from importlib.metadata import version

from click.testing import CliRunner

from promptverse.cli import main


def test_version_flag_prints_the_installed_version() -> None:
    """``prompt --version`` reports the version from the package metadata."""
    result = CliRunner().invoke(main, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"prompt, version {version('promptverse')}"


def test_help_describes_the_tool() -> None:
    """``prompt --help`` shows usage and the group description."""
    result = CliRunner().invoke(main, ["--help"], prog_name="prompt")

    assert result.exit_code == 0
    assert "Usage: prompt" in result.output
    assert "Version-control LLM prompts" in result.output
