"""
CLI commands contributed by splent_feature_legal.

These commands are auto-discovered by the framework and exposed in the
SPLENT CLI under the ``feature:legal`` group.

Usage::

    splent feature:legal hello
"""

import click


@click.command("hello")
def hello():
    """Example command, replace it with your own."""
    click.echo("  Hello from splent_feature_legal!")


cli_commands = [hello]
