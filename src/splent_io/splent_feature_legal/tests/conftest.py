from datetime import date

import pytest

from splent_framework.fixtures.fixtures import *  # noqa: F401,F403


def _make_document(
    slug="privacy-policy",
    title="Privacy Policy",
    kind="privacy",
    content="<p>What we keep.</p>",
    acceptance_required=False,
    published=True,
    texts=None,
    effective_on: date | None = None,
):
    """A document with one version, published or a draft. Run it inside an
    app context. Returns (document id, version id)."""
    from splent_io.splent_feature_legal.services import LegalService

    service = LegalService()
    document = service.create_document(
        title, slug=slug, kind=kind, acceptance_required=acceptance_required
    )
    version = service.save_draft(
        document,
        texts or {"en": (title, content)},
        effective_on=effective_on,
        require_default_locale=False,
    )
    if published:
        service.publish(version)
    return document.id, version.id


def _add_version(
    document_id,
    content="<p>Version two.</p>",
    title=None,
    requires_reacceptance=False,
    effective_on: date | None = None,
    published=True,
    change_summary="",
):
    """Another version of a document. Run it inside an app context. Returns
    the version id."""
    from splent_io.splent_feature_legal.services import LegalService

    service = LegalService()
    document = service.get_by_id(document_id)
    version = service.save_draft(
        document,
        {"en": (title or document.title, content)},
        change_summary=change_summary,
        effective_on=effective_on,
        requires_reacceptance=requires_reacceptance,
        require_default_locale=False,
    )
    if published:
        service.publish(version)
    return version.id


@pytest.fixture
def make_document():
    """make_document(slug=..., content=..., published=True, ...): a document
    with one version. Call it inside an app context."""
    return _make_document


@pytest.fixture
def add_version():
    """add_version(document_id, content=..., requires_reacceptance=False,
    ...): another version of a document. Call it inside an app context."""
    return _add_version


@pytest.fixture
def legal_registry():
    """The registry of third parties, cookies and gate exemptions, emptied
    for the test and given back as the product left it when the test ends."""
    from splent_io.splent_feature_legal import registry

    parties, cookies = dict(registry._third_parties), dict(registry._cookies)
    exemptions = set(registry._gate_exemptions)
    registry.clear_registry()
    yield registry
    registry.clear_registry()
    registry._third_parties.update(parties)
    registry._cookies.update(cookies)
    registry._gate_exemptions.update(exemptions)


@pytest.fixture(autouse=True)
def site_in_english(request, monkeypatch):
    """The site speaks English, the language these tests assert, whatever the
    product they run in speaks. A test that reads another one asks for it."""
    if not {"test_app", "test_client", "test_client_module"} & set(
        request.fixturenames
    ):
        return
    config = request.getfixturevalue("test_app").config
    supported = list(config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "en" not in supported:
        monkeypatch.setitem(config, "BABEL_SUPPORTED_LOCALES", [*supported, "en"])
    monkeypatch.setitem(config, "BABEL_DEFAULT_LOCALE", "en")
