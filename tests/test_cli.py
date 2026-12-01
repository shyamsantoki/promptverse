"""Tests for the top-level ``prompt`` command group."""

from importlib.metadata import version

import click
from click.testing import CliRunner

from promptverse.cli import main
from promptverse.cli.group import PromptverseGroup
from promptverse.errors import ErrorCode, PromptverseError


def test_version_flag_prints_the_installed_version() -> None:
    """``prompt --version`` reports the version from the package metadata."""
    result = CliRunner().invoke(main, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"prompt, version {version('promptverse-py')}"


def test_help_describes_the_tool() -> None:
    """``prompt --help`` shows usage and the group description."""
    result = CliRunner().invoke(main, ["--help"], prog_name="prompt")

    assert result.exit_code == 0
    assert "Usage: prompt" in result.output
    assert "Version-control LLM prompts" in result.output


@click.group(cls=PromptverseGroup)
def sample() -> None:
    """A throwaway group that uses the same error handling as the real one."""


@sample.command()
def fail() -> None:
    """Raise a domain error with a hint."""
    raise PromptverseError(
        ErrorCode.NO_ACTIVE, "nothing is active", ["pass --version PARENT"]
    )


@sample.command()
def interrupt() -> None:
    """Behave as if the user pressed Ctrl-C."""
    raise KeyboardInterrupt


@sample.command()
def succeed() -> None:
    """Print a line and succeed."""
    click.echo("done")


def test_a_domain_error_goes_to_stderr_with_its_hints_and_exits_1() -> None:
    """Nothing is printed on stdout, so scripts can rely on it being empty."""
    result = CliRunner().invoke(sample, ["fail"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert (
        result.stderr
        == "error[E_NO_ACTIVE]: nothing is active\n  hint: pass --version PARENT\n"
    )


def test_an_interrupt_exits_with_130() -> None:
    """Ctrl-C is reported on stderr and has its own exit code."""
    result = CliRunner().invoke(sample, ["interrupt"])

    assert (result.exit_code, result.stdout, result.stderr) == (
        130,
        "",
        "interrupted\n",
    )


def test_a_successful_command_exits_0_and_prints_to_stdout() -> None:
    """The group adds nothing when everything works."""
    result = CliRunner().invoke(sample, ["succeed"])

    assert (result.exit_code, result.stdout, result.stderr) == (0, "done\n", "")


def test_a_usage_error_keeps_clicks_exit_code_2() -> None:
    """An unknown command is a usage error, not a domain error."""
    result = CliRunner().invoke(sample, ["nonsense"])

    assert result.exit_code == 2
