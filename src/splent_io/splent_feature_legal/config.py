"""
legal feature configuration.

[tool.splent.config_schema] in pyproject.toml declares every key this
feature reads, and the framework resolves each one into app.config, typed,
right after inject_config: the default, the product's [tool.splent.config],
then the environment. An empty value keeps the default, so a blank line in
a .env does not stop asking for the texts an account has to accept.
"""


def inject_config(app):
    """Nothing to derive: the framework resolves every declared key."""
