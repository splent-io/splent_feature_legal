"""
Functional tests for splent_feature_legal.

Functional tests use Flask's test client to exercise full HTTP
request/response cycles (GET, POST, redirects, rendered HTML).
"""

from datetime import timedelta

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_legal.models import utcnow


def _tomorrow():
    return (utcnow() + timedelta(days=1)).date()


def _sign_in_as_admin(test_client):
    with test_client.application.app_context():
        user = UserRepository().create(
            email="admin-legal@example.com",
            password="analytical",
            active=True,
            role="admin",
        )
        user_id = user.id
    with test_client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def test_page_renders_the_version_in_force(test_client, make_document):
    """A legal page is served with its title, its HTML and its version."""
    with test_client.application.app_context():
        make_document(content="<p><strong>Data Controller.</strong> Someone.</p>")
    response = test_client.get("/legal/privacy-policy")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Privacy Policy" in html
    assert "<strong>Data Controller.</strong>" in html
    assert "Version 1" in html


def test_unknown_page_returns_404(test_client):
    """An unknown slug returns 404."""
    response = test_client.get("/legal/does-not-exist")
    assert response.status_code == 404


def test_a_document_with_only_a_draft_is_hidden(test_client, make_document):
    """A document that never published a version is not served."""
    with test_client.application.app_context():
        make_document("terms", title="Terms", kind="terms", published=False)
    assert test_client.get("/legal/terms").status_code == 404
    assert test_client.get("/legal/terms/versions").status_code == 404
    assert test_client.get("/legal/terms/versions/1").status_code == 404


def test_an_earlier_version_stays_readable(test_client, make_document, add_version):
    """Publishing version 2 keeps version 1 at its own address, marked as
    replaced, and the page itself shows version 2."""
    with test_client.application.app_context():
        document_id, _first = make_document(content="<p>The first words.</p>")
        add_version(
            document_id, content="<p>The second words.</p>", change_summary="Clearer"
        )

    current = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "The second words." in current
    assert "The first words." not in current

    first = test_client.get("/legal/privacy-policy/versions/1")
    assert first.status_code == 200
    first = first.get_data(as_text=True)
    assert "The first words." in first
    assert "until a later version replaced it" in first

    history = test_client.get("/legal/privacy-policy/versions").get_data(as_text=True)
    assert "/legal/privacy-policy/versions/1" in history
    assert "/legal/privacy-policy/versions/2" in history
    assert "Clearer" in history


def test_a_scheduled_version_is_announced_and_readable(
    test_client, make_document, add_version
):
    with test_client.application.app_context():
        document_id, _first = make_document(content="<p>Now.</p>")
        add_version(document_id, content="<p>Soon.</p>", effective_on=_tomorrow())
    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "Now." in page
    assert "comes into force on" in page
    later = test_client.get("/legal/privacy-policy/versions/2").get_data(as_text=True)
    assert "Soon." in later


def test_the_page_follows_the_reader_language(test_client, make_document):
    app = test_client.application
    supported = app.config.get("BABEL_SUPPORTED_LOCALES")
    app.config["BABEL_SUPPORTED_LOCALES"] = ["en", "es"]
    try:
        with app.app_context():
            make_document(
                texts={
                    "en": ("Privacy notice", "<p>In English.</p>"),
                    "es": ("Aviso de privacidad", "<p>En español.</p>"),
                }
            )
        with test_client.session_transaction() as session:
            session["locale"] = "es"
        page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
        assert "Aviso de privacidad" in page
        assert "En español." in page
    finally:
        app.config["BABEL_SUPPORTED_LOCALES"] = supported


def test_the_privacy_notice_lists_the_declared_third_parties(
    test_client, make_document, legal_registry
):
    legal_registry.register_third_party(
        "zenodo",
        "Zenodo (CERN)",
        purpose="Publishes the datasets you deposit.",
        data=["Names and ORCID iDs of the authors"],
        country="Switzerland",
        legal_basis="Performance of the deposit",
        hosts=["zenodo.org"],
    )
    with test_client.application.app_context():
        make_document()
    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "Zenodo (CERN)" in page
    assert "Names and ORCID iDs of the authors" in page


def test_a_version_keeps_the_list_it_was_published_with(
    test_client, make_document, add_version, legal_registry, no_access_policies
):
    """A service declared after a version was published is not on it, nor
    one that stopped being declared taken off: the list changes with a new
    version, which the panel asks for."""
    legal_registry.register_third_party(
        "zenodo", "Zenodo (CERN)", purpose="Publishes the datasets you deposit."
    )
    with test_client.application.app_context():
        document_id, _first = make_document()
    legal_registry.clear_registry()
    legal_registry.register_third_party(
        "orcid", "ORCID", purpose="Signs you in with your ORCID iD."
    )

    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "Zenodo (CERN)" in page
    assert "ORCID" not in page
    _sign_in_as_admin(test_client)
    panel = test_client.get(f"/admin/legal/{document_id}").get_data(as_text=True)
    assert "are not the ones the latest version lists" in panel
    assert "List out of date" in test_client.get("/admin/legal").get_data(as_text=True)

    with test_client.application.app_context():
        add_version(document_id, content="<p>What we keep.</p>")
    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "ORCID" in page
    assert "Zenodo (CERN)" not in page
    first = test_client.get("/legal/privacy-policy/versions/1").get_data(as_text=True)
    assert "Zenodo (CERN)" in first
    assert "ORCID" not in first
    panel = test_client.get(f"/admin/legal/{document_id}").get_data(as_text=True)
    assert "are not the ones the latest version lists" not in panel


def test_the_list_is_kept_in_each_language(test_client, make_document, legal_registry):
    from flask_babel import get_locale

    app = test_client.application
    supported = app.config.get("BABEL_SUPPORTED_LOCALES")
    app.config["BABEL_SUPPORTED_LOCALES"] = ["en", "es"]
    legal_registry.register_third_party(
        "zenodo",
        "Zenodo (CERN)",
        purpose=lambda: (
            "Publica tus depósitos." if str(get_locale()) == "es" else "Publishes them."
        ),
    )
    try:
        with app.app_context():
            make_document()
        legal_registry.clear_registry()
        assert "Publishes them." in test_client.get("/legal/privacy-policy").get_data(
            as_text=True
        )
        with test_client.session_transaction() as session:
            session["locale"] = "es"
        page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
        assert "Publica tus depósitos." in page
    finally:
        app.config["BABEL_SUPPORTED_LOCALES"] = supported


def test_a_version_published_for_a_scheduled_day_takes_its_place(
    test_client, make_document, add_version
):
    """Correcting a scheduled version is a new one for the same day. The
    page announces the correction, and the one it replaced says it never
    came into force."""
    day = (utcnow() + timedelta(days=10)).date()
    with test_client.application.app_context():
        document_id, _first = make_document(content="<p>Now.</p>")
        add_version(document_id, content="<p>Soon, with a typo.</p>", effective_on=day)
        add_version(document_id, content="<p>Soon.</p>", effective_on=day)
    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "Version 3 comes into force on" in page
    second = test_client.get("/legal/privacy-policy/versions/2").get_data(as_text=True)
    assert "It is never in force." in second
    history = test_client.get("/legal/privacy-policy/versions").get_data(as_text=True)
    assert "never in force" in history


def test_no_list_claims_there_are_no_third_parties(
    test_client, make_document, legal_registry
):
    with test_client.application.app_context():
        make_document()
    page = test_client.get("/legal/privacy-policy").get_data(as_text=True)
    assert "Services that receive personal data" not in page


def test_the_cookie_policy_lists_the_declared_cookies(
    test_client, make_document, legal_registry
):
    legal_registry.register_cookie(
        "remember_token",
        category="necessary",
        purpose="Keeps you signed in when you ask to be remembered.",
        duration="1 year",
    )
    legal_registry.register_cookie(
        "_pk_id", category="analytics", purpose="Counts visits.", duration="13 months"
    )
    with test_client.application.app_context():
        make_document("cookie-policy", title="Cookies", kind="cookies")
    page = test_client.get("/legal/cookie-policy").get_data(as_text=True)
    assert "remember_token" in page
    assert "Keeps you signed in when you ask to be remembered." in page
    assert page.index("Strictly necessary") < page.index("Analytics")
    assert page.index("remember_token") < page.index("_pk_id")


def test_the_footer_links_the_documents_in_force(test_client, make_document):
    from splent_io.splent_feature_legal.hooks import legal_footer_links

    with test_client.application.app_context():
        make_document("terms", title="Terms of use", kind="terms")
        make_document("privacy-policy", title="Privacy notice", kind="privacy")
        make_document("draft", title="Draft", kind="other", published=False)
    with test_client.application.test_request_context():
        html = legal_footer_links()
    assert html.index("/legal/privacy-policy") < html.index("/legal/terms")
    assert "/legal/draft" not in html


def test_admin_index_requires_login(test_client):
    """The admin screen is behind login (302 to the login page)."""
    response = test_client.get("/admin/legal")
    assert response.status_code == 302
