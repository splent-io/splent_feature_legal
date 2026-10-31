"""[tool.splent.config_schema] declares every setting.

The schema is what product:validate checks a product's value against and
what the framework resolves at boot, so every key of [tool.splent.config]
is in it and the framework puts its default in app.config.
"""

import tomllib
from pathlib import Path

import pytest
from flask import Flask

from splent_io.splent_feature_legal.config import inject_config

schema = pytest.importorskip("splent_framework.params.schema")
runtime = pytest.importorskip("splent_framework.params.runtime")

PYPROJECT = Path(__file__).resolve().parents[5] / "pyproject.toml"


@pytest.fixture
def data():
    if not PYPROJECT.is_file():
        pytest.skip("an installed package ships no pyproject.toml")
    with open(PYPROJECT, "rb") as handle:
        return tomllib.load(handle)


@pytest.fixture
def declared(data):
    return schema.read_pyproject("splent_feature_legal", data)


def test_the_schema_can_be_used(declared):
    assert declared.errors == []


def test_every_setting_is_declared(declared, data):
    assert set(declared.params) == set(data["tool"]["splent"]["config"])


def test_the_framework_resolves_the_defaults(declared, monkeypatch):
    """config.py reads nothing: every key reaches app.config through the
    framework, typed."""
    for key in declared.params:
        monkeypatch.delenv(key, raising=False)
    app = Flask(__name__)
    registry = runtime.ParamRegistry()
    registry.add(declared)
    app.extensions[runtime.PARAMS_KEY] = registry

    inject_config(app)
    runtime.resolve_feature(app, "splent_io.splent_feature_legal")

    for key, param in declared.params.items():
        assert param.default == app.config[key], key


def test_an_open_endpoint_is_blueprint_dot_view(declared):
    param = declared.params["LEGAL_GATE_OPEN_ENDPOINTS"]
    assert param.convert("profile.delete,data.export") == [
        "profile.delete",
        "data.export",
    ]
    with pytest.raises(schema.ParamError, match="got '/profile/delete'"):
        param.convert(["/profile/delete"])
