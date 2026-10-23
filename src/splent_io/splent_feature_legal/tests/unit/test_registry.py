"""The third parties and cookies the features declare.

The privacy notice and the cookie policy list what is declared here, so a
declaration that a page could not show (a host with a scheme, a cookie of
no known category) fails where it is written.
"""

import pytest


def _zenodo(registry, **overrides):
    values = {
        "purpose": "Publishes the datasets you deposit.",
        "data": ["Names of the authors", lambda: "ORCID iDs of the authors"],
        "country": "Switzerland",
        "legal_basis": "Performance of the deposit",
        "privacy_url": "https://about.zenodo.org/privacy-policy/",
        "hosts": ["zenodo.org", "*.zenodo.org"],
    }
    values.update(overrides)
    registry.register_third_party("zenodo", "Zenodo (CERN)", **values)


def test_a_third_party_reads_as_declared(legal_registry):
    _zenodo(legal_registry)
    (party,) = legal_registry.third_parties()
    assert party["name"] == "Zenodo (CERN)"
    assert party["data"] == ["Names of the authors", "ORCID iDs of the authors"]
    assert party["hosts"] == ["zenodo.org", "*.zenodo.org"]


def test_the_declaring_feature_is_the_callers_package(legal_registry):
    """A feature declares from its own package, and the pages can say who
    asked for each entry without the feature naming itself."""
    code = compile(
        "register_cookie('zenodo_seen', category='necessary', "
        "purpose='Remembers a notice', duration='1 day')",
        "<zenodo>",
        "exec",
    )
    exec(
        code,
        {
            "__name__": "splent_io.splent_feature_zenodo.legal",
            "register_cookie": legal_registry.register_cookie,
        },
    )
    (cookie,) = legal_registry.cookies()
    assert cookie["feature"] == "splent_feature_zenodo"


def test_declaring_a_key_again_replaces_it(legal_registry):
    _zenodo(legal_registry)
    _zenodo(legal_registry, country="Switzerland and the EU")
    (party,) = legal_registry.third_parties()
    assert party["country"] == "Switzerland and the EU"


@pytest.mark.parametrize(
    "host", ["https://zenodo.org", "zenodo.org/api", "zenodo.org:443", "zenodo", ""]
)
def test_a_host_is_a_bare_host_name(legal_registry, host):
    with pytest.raises(ValueError):
        _zenodo(legal_registry, hosts=[host])


def test_a_third_party_needs_a_key_a_name_and_a_purpose(legal_registry):
    with pytest.raises(ValueError):
        legal_registry.register_third_party(" ", "Zenodo", purpose="Deposits")
    with pytest.raises(ValueError):
        legal_registry.register_third_party("zenodo", "", purpose="Deposits")
    with pytest.raises(ValueError):
        legal_registry.register_third_party("zenodo", "Zenodo", purpose="")


def test_the_hosts_are_listed_once_each(legal_registry):
    _zenodo(legal_registry)
    legal_registry.register_third_party(
        "orcid", "ORCID", purpose="Signs you in", hosts=["orcid.org", "zenodo.org"]
    )
    assert legal_registry.third_party_hosts() == [
        "*.zenodo.org",
        "orcid.org",
        "zenodo.org",
    ]


def test_cookies_are_listed_by_category_then_name(legal_registry):
    _zenodo(legal_registry)
    legal_registry.register_cookie(
        "view_cookie", category="analytics", purpose="Counts views", duration="1 day"
    )
    legal_registry.register_cookie(
        lambda: "uvlhub_session",
        category="necessary",
        purpose="Keeps your session",
        duration="31 days",
        feature="splent_framework",
    )
    legal_registry.register_cookie(
        "zenodo_session",
        category="necessary",
        purpose="Signs you in to Zenodo",
        duration="Until you close the browser",
        third_party="zenodo",
    )
    cookies = legal_registry.cookies()
    assert [c["name"] for c in cookies] == [
        "uvlhub_session",
        "zenodo_session",
        "view_cookie",
    ]
    assert cookies[0]["feature"] == "splent_framework"
    assert cookies[0]["provider"] == ""
    assert cookies[1]["provider"] == "Zenodo (CERN)"


def test_a_cookie_has_a_known_category(legal_registry):
    with pytest.raises(ValueError):
        legal_registry.register_cookie(
            "_ga", category="marketing", purpose="Tracks you", duration="2 years"
        )
    with pytest.raises(ValueError):
        legal_registry.register_cookie(
            "", category="necessary", purpose="Nothing", duration="1 day"
        )


def test_legal_declares_the_session_cookie(test_app):
    """Every product sets the framework's session cookie, and legal lists it
    under the name the product gives it."""
    from splent_io.splent_feature_legal import registry

    with test_app.test_request_context():
        names = [c["name"] for c in registry.cookies()]
        assert test_app.config.get("SESSION_COOKIE_NAME", "session") in names
