"""Command line interface for promptverse, installed as ``prompt``."""

import click


@click.group()
@click.version_option(package_name="promptverse", prog_name="prompt")
def main() -> None:
    """Version-control LLM prompts stored as plain files in a git repository."""
