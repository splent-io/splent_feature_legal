"""
legal feature configuration.

Reads this feature's environment variables into Flask app.config, which is
what templates and services see.

Every variable read here belongs under [tool.splent.config] in
pyproject.toml as well, with the same default. That block is how a product
learns the knob exists and what happens if it leaves it alone, and the two
disagreeing means behaviour depends on whether product:env --merge has run.

[tool.splent.config_schema] declares each one's type. A framework that
reads it (1.22.0 and later) resolves them itself right after inject_config,
so a value of the wrong type stops the start there instead of keeping the
default below. An older one leaves them to this module.

To regenerate from source code: splent feature:inject-config splent_feature_legal
"""

import os


def inject_config(app):
    # An unset or empty value keeps the gate on: a blank line in a .env
    # must not quietly stop asking for the texts an account has to accept.
    gate = os.getenv("LEGAL_ACCEPTANCE_GATE", "")
    open_endpoints = os.getenv("LEGAL_GATE_OPEN_ENDPOINTS", "")
    app.config.update(
        {
            # A signed-in account with a required text to accept (one it
            # never accepted, or a version that asks again) is sent to
            # /legal/accept before any other page. A product that asks only
            # at sign-up sets this to false.
            "LEGAL_ACCEPTANCE_GATE": gate.strip().lower() not in ("0", "false", "no"),
            # Endpoints, comma separated, that such an account may still
            # open, besides legal's own pages and the ones the features keep
            # open themselves (registry.register_gate_exemption).
            "LEGAL_GATE_OPEN_ENDPOINTS": [
                endpoint.strip()
                for endpoint in open_endpoints.split(",")
                if endpoint.strip()
            ],
        }
    )
