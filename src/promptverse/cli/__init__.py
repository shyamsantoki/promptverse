"""Command line interface for promptverse, installed as ``prompt``."""

import click

from promptverse.cli.activate import downgrade_command, upgrade_command
from promptverse.cli.add import add_command
from promptverse.cli.delete import delete_command
from promptverse.cli.env import Environment
from promptverse.cli.group import PromptverseGroup
from promptverse.cli.housekeeping import destroy_command, rename_command, sync_command
from promptverse.cli.init import init_command
from promptverse.cli.reading import (
    current_command,
    diff_command,
    heads_command,
    list_command,
    log_command,
)
from promptverse.cli.seal import seal_command
from promptverse.cli.tag import tag_group
from promptverse.cli.update import update_command
from promptverse.cli.validating import validate_command


@click.group(cls=PromptverseGroup)
@click.version_option(package_name="promptverse-py", prog_name="prompt")
@click.pass_context
def main(ctx: click.Context) -> None:
    """Version-control LLM prompts stored as plain files in a git repository."""
    if ctx.obj is None:
        ctx.obj = Environment.system()


main.add_command(init_command)
main.add_command(add_command)
main.add_command(upgrade_command)
main.add_command(downgrade_command)
main.add_command(seal_command)
main.add_command(update_command)
main.add_command(list_command)
main.add_command(current_command)
main.add_command(heads_command)
main.add_command(log_command)
main.add_command(diff_command)
main.add_command(tag_group)
main.add_command(rename_command)
main.add_command(sync_command)
main.add_command(delete_command)
main.add_command(destroy_command)
main.add_command(validate_command)
