"""The Click group that turns domain errors and interrupts into exit codes."""

from typing import Any

import click

from promptverse.errors import PromptverseError

EXIT_DOMAIN_ERROR = 1
EXIT_INTERRUPTED = 130


class PromptverseGroup(click.Group):
    """A command group that reports errors the way the spec describes.

    A ``PromptverseError`` is written to stderr as ``error[CODE]: message`` with
    its hints, and the command exits with 1. An interrupt exits with 130. Usage
    errors keep Click's own exit code of 2.
    """

    def invoke(self, ctx: click.Context) -> Any:
        """Run the chosen subcommand and translate failures into exit codes.

        Args:
            ctx: The Click context of this run.

        Returns:
            Whatever the subcommand returns.
        """
        try:
            return super().invoke(ctx)
        except PromptverseError as err:
            click.echo(err.render(), err=True)
            ctx.exit(EXIT_DOMAIN_ERROR)
        except KeyboardInterrupt:
            click.echo("interrupted", err=True)
            ctx.exit(EXIT_INTERRUPTED)
