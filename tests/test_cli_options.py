"""Tests for the options shared by commands."""

from pathlib import Path

import click
from click.testing import CliRunner

from promptverse.cli.options import (
    common_options,
    confirm_options,
    json_option,
    local_option,
    mutating_options,
    read_options,
)


@click.command()
@common_options
@mutating_options
def sample(
    config: Path | None, no_input: bool, no_color: bool, dry_run: bool, quiet: bool
) -> None:
    """Print the options it received, to show they parse."""
    click.echo(f"{config} {no_input} {no_color} {dry_run} {quiet}")


def run(*args: str) -> str:
    """Run the sample command and return what it printed."""
    result = CliRunner().invoke(sample, list(args))
    assert result.exit_code == 0, result.output
    return result.output.strip()


def test_every_option_defaults_to_off_or_none() -> None:
    """Without flags nothing is set."""
    assert run() == "None False False False False"


def test_each_flag_turns_its_option_on() -> None:
    """The long names set the matching parameter."""
    assert (
        run("--no-input", "--no-color", "--dry-run", "--quiet")
        == "None True True True True"
    )


def test_config_takes_a_path() -> None:
    """The path is passed through as a Path."""
    assert run("--config", "other.toml").startswith("other.toml ")


def test_quiet_has_a_short_form() -> None:
    """-q is the same as --quiet."""
    assert run("-q").endswith("False False False True")


def test_a_directory_is_not_accepted_as_a_config_file(tmp_path: Path) -> None:
    """--config must name a file, so a directory is a usage error."""
    result = CliRunner().invoke(sample, ["--config", str(tmp_path)])

    assert result.exit_code == 2


@click.command()
@confirm_options
def confirming(yes: bool) -> None:
    """Print whether --yes was given."""
    click.echo(str(yes))


def test_yes_defaults_to_off_and_has_a_long_and_a_short_form() -> None:
    """--yes and -y both skip the questions."""
    runner = CliRunner()

    assert [
        runner.invoke(confirming, args).output.strip()
        for args in ([], ["--yes"], ["-y"])
    ] == [
        "False",
        "True",
        "True",
    ]


@click.command()
@read_options
def reading(as_json: bool, local: bool) -> None:
    """Print the read options it received."""
    click.echo(f"{as_json} {local}")


def test_read_options_default_to_off_and_turn_on_by_name() -> None:
    """--json and --local are independent switches."""
    runner = CliRunner()

    assert [
        runner.invoke(reading, args).output.strip()
        for args in ([], ["--json"], ["--local"], ["--json", "--local"])
    ] == ["False False", "True False", "False True", "True True"]


@click.command()
@json_option
def only_json(as_json: bool) -> None:
    """Take --json and nothing else."""
    click.echo(str(as_json))


@click.command()
@local_option
def only_local(local: bool) -> None:
    """Take --local and nothing else."""
    click.echo(str(local))


def test_json_and_local_can_be_taken_on_their_own() -> None:
    """A command that prints no times need not accept --local."""
    runner = CliRunner()

    assert runner.invoke(only_json, ["--json"]).output.strip() == "True"
    assert runner.invoke(only_local, ["--local"]).output.strip() == "True"
    assert runner.invoke(only_json, ["--local"]).exit_code == 2
