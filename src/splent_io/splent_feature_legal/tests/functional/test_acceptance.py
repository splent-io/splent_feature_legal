"""Accepting the legal texts: at sign-up, and again when a version asks.

No form opened an account with any record of what it agreed to, and a
change to the terms reached nobody. Now a document can be required: the
sign-up form asks for the version in force and records it, an account that
has something to accept meets the acceptance page before any other, and
every acceptance names the version, the moment and the channel.
"""

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_legal.models import LegalAcceptance
from splent_io.splent_feature_legal.services import LegalService

# signup is optional for legal, and the neutral app of the release gate holds
# only what the tests import: this import is what puts signup's form in it.
try:
    from splent_io.splent_feature_signup.forms import SignupForm
except ImportError:  # a product without signup
    SignupForm = None

# The second password box is dropped by the form when the product does not
# ask for it.
SIGNUP = {
    "email": "ada-legal@example.com",
    "password": "analytical",
    "confirm_password": "analytical",
    # profile asks for them, in an app that has it.
    "name": "Ada",
    "surname": "Lovelace",
}


def _token(app):
    with app.app_context():
        return LegalService().current_token()


def _acceptances(app, email):
    with app.app_context():
        user = db.session.query(User).filter_by(email=email).first()
        if user is None:
            return None
        return [
            (a.version_id, a.channel)
            for a in LegalAcceptance.query.filter_by(user_id=user.id)
        ]


def _signed_in(test_client, email="reader-legal@example.com"):
    with test_client.application.app_context():
        user = UserRepository().create(
            email=email, password="analytical", active=True, role="user"
        )
        user_id = user.id
    with test_client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return user_id


@pytest.fixture
def required(test_client, make_document):
    """A privacy notice and terms of use, both asked at sign-up."""
    with test_client.application.app_context():
        _privacy, privacy_v1 = make_document(acceptance_required=True)
        terms, terms_v1 = make_document(
            "terms", title="Terms of use", kind="terms", acceptance_required=True
        )
    return {"terms": terms, "privacy_v1": privacy_v1, "terms_v1": terms_v1}


# ── Sign-up ──────────────────────────────────────────────────────────────


@pytest.fixture
def signup(test_client):
    """The sign-up form, in an app that has one; the test is skipped otherwise.

    Nobody else checks the sign-up here: a captcha the product installed
    would refuse every post of these tests. They are put back afterwards.
    """
    rules = {rule.rule for rule in test_client.application.url_map.iter_rules()}
    if SignupForm is None or "/signup/" not in rules:
        pytest.skip("the app under test has no signup")
    from splent_io.splent_feature_signup.signals import signup_submitting

    checks = list(signup_submitting.receivers_for(None))
    for check in checks:
        signup_submitting.disconnect(check)
    try:
        yield
    finally:
        for check in checks:
            signup_submitting.connect(check)


def test_the_signup_form_asks_for_the_versions_in_force(test_client, signup, required):
    html = test_client.get("/signup/").get_data(as_text=True)
    assert 'name="legal_acceptance"' in html
    assert f'value="{_token(test_client.application)}"' in html
    assert "/legal/privacy-policy/versions/1" in html
    assert "/legal/terms/versions/1" in html
    assert "I have read" in html and "I accept" in html


def test_a_signup_without_the_box_opens_no_account(test_client, signup, required):
    response = test_client.post("/signup/", data=SIGNUP)
    assert response.status_code == 200
    assert "Tick the box" in response.get_data(as_text=True)
    assert _acceptances(test_client.application, SIGNUP["email"]) is None


def test_a_signup_with_a_stale_box_opens_no_account(
    test_client, signup, required, add_version
):
    stale = _token(test_client.application)
    with test_client.application.app_context():
        add_version(required["terms"])
    response = test_client.post("/signup/", data={**SIGNUP, "legal_acceptance": stale})
    assert response.status_code == 200
    assert "changed while you were reading" in response.get_data(as_text=True)
    assert _acceptances(test_client.application, SIGNUP["email"]) is None


def test_a_signup_with_the_box_records_what_was_accepted(test_client, signup, required):
    token = _token(test_client.application)
    response = test_client.post("/signup/", data={**SIGNUP, "legal_acceptance": token})
    assert response.status_code == 302
    assert sorted(_acceptances(test_client.application, SIGNUP["email"])) == sorted(
        [(required["privacy_v1"], "signup"), (required["terms_v1"], "signup")]
    )
    # Nothing left to accept, so the next page is not held back.
    assert "/legal/accept" not in test_client.get("/admin/legal").headers.get(
        "Location", ""
    )


def test_with_nothing_required_the_form_asks_for_nothing(
    test_client, signup, make_document
):
    with test_client.application.app_context():
        make_document()
    html = test_client.get("/signup/").get_data(as_text=True)
    assert 'name="legal_acceptance"' not in html
    response = test_client.post("/signup/", data=SIGNUP)
    assert response.status_code == 302
    assert _acceptances(test_client.application, SIGNUP["email"]) == []


# ── The acceptance page ──────────────────────────────────────────────────


def test_an_account_with_something_to_accept_is_sent_to_accept_it(
    test_client, required
):
    _signed_in(test_client)
    response = test_client.get("/admin/legal")
    assert response.status_code == 302
    assert "/legal/accept?next=/admin/legal" in response.headers["Location"]


def test_the_api_gets_403_with_the_address_to_accept(test_client, required):
    _signed_in(test_client)
    response = test_client.get("/admin/legal", headers={"Accept": "application/json"})
    assert response.status_code == 403
    body = response.get_json()
    assert body["error"] == "legal_acceptance_required"
    assert body["accept_url"].endswith("/legal/accept")


def test_the_texts_and_the_way_out_stay_open(test_client, required):
    _signed_in(test_client)
    assert test_client.get("/legal/privacy-policy").status_code == 200
    assert test_client.get("/legal/terms/versions/1").status_code == 200
    assert test_client.get("/legal/accept").status_code == 200


def test_accepting_records_it_and_goes_back(test_client, required):
    user_id = _signed_in(test_client)
    page = test_client.get("/legal/accept?next=/admin/legal").get_data(as_text=True)
    assert "/legal/terms/versions/1" in page
    response = test_client.post(
        "/legal/accept",
        data={
            "legal_acceptance": _token(test_client.application),
            "next": "/admin/legal",
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/legal")
    with test_client.application.app_context():
        channels = {a.channel for a in LegalService().acceptances_of(user_id)}
    assert channels == {"prompt"}
    # A plain account is refused by the panel itself, no longer by legal.
    assert test_client.get("/admin/legal").status_code == 403


def test_the_acceptance_page_never_sends_elsewhere(test_client, required):
    _signed_in(test_client)
    response = test_client.post(
        "/legal/accept",
        data={
            "legal_acceptance": _token(test_client.application),
            "next": "https://elsewhere.example/",
        },
    )
    assert response.status_code == 302
    assert "elsewhere.example" not in response.headers["Location"]


def test_a_version_that_asks_again_is_asked_again(test_client, required, add_version):
    user_id = _signed_in(test_client)
    with test_client.application.app_context():
        LegalService().record_acceptance(
            user_id, [required["privacy_v1"], required["terms_v1"]], "signup"
        )
        add_version(required["terms"], content="<p>Quiet fix.</p>")
    assert test_client.get("/admin/legal").status_code == 403

    with test_client.application.app_context():
        terms_v3 = add_version(
            required["terms"], content="<p>New rules.</p>", requires_reacceptance=True
        )
    response = test_client.get("/admin/legal")
    assert response.status_code == 302
    assert "/legal/accept" in response.headers["Location"]
    page = test_client.get("/legal/accept").get_data(as_text=True)
    assert "/legal/terms/versions/3" in page
    assert "/legal/privacy-policy/versions" not in page

    with test_client.application.app_context():
        pending = LegalService().pending_for(user_id)
        token = LegalService.acceptance_token(pending)
    test_client.post("/legal/accept", data={"legal_acceptance": token})
    with test_client.application.app_context():
        latest = LegalService().acceptances_of(user_id)[-1]
    assert (latest.version_id, latest.channel) == (terms_v3, "reaccept")
    assert test_client.get("/admin/legal").status_code == 403


def test_a_feature_keeps_its_page_open_to_an_account_that_has_not_accepted(
    test_client, required, legal_registry
):
    """Deleting the account or exporting its data are rights whether it
    accepts or not: the feature that serves them keeps the page open."""
    _signed_in(test_client)
    assert test_client.get("/admin/legal").status_code == 302
    legal_registry.register_gate_exemption("legal.admin_index")
    # Open past legal, and refused by the panel itself.
    assert test_client.get("/admin/legal").status_code == 403
    assert test_client.get("/admin/legal/new").status_code == 302
    with pytest.raises(ValueError):
        legal_registry.register_gate_exemption(" ")


def test_a_product_keeps_a_page_open_from_its_configuration(test_client, required):
    app = test_client.application
    app.config["LEGAL_GATE_OPEN_ENDPOINTS"] = ["legal.admin_index"]
    try:
        _signed_in(test_client)
        assert test_client.get("/admin/legal").status_code == 403
        assert test_client.get("/admin/legal/new").status_code == 302
    finally:
        app.config["LEGAL_GATE_OPEN_ENDPOINTS"] = []


def test_the_gate_can_be_turned_off(test_client, required):
    app = test_client.application
    app.config["LEGAL_ACCEPTANCE_GATE"] = False
    try:
        _signed_in(test_client)
        assert test_client.get("/admin/legal").status_code == 403
    finally:
        app.config["LEGAL_ACCEPTANCE_GATE"] = True


def test_the_accepted_page_lists_what_the_account_accepted(test_client, required):
    user_id = _signed_in(test_client)
    with test_client.application.app_context():
        LegalService().record_acceptance(user_id, [required["terms_v1"]], "signup")
    html = test_client.get("/legal/accepted").get_data(as_text=True)
    assert "/legal/terms/versions/1" in html


# ── For the features that open accounts elsewhere ────────────────────────


def test_another_feature_draws_the_same_box(test_client, required):
    app = test_client.application
    with app.test_request_context():
        service = LegalService()
        html = str(service.acceptance_box(error="Tick it"))
        token = service.current_token()
    assert 'name="legal_acceptance"' in html
    assert f'value="{token}"' in html
    assert "/legal/terms/versions/1" in html
    assert "Tick it" in html


def test_with_nothing_to_accept_the_box_is_empty(test_client):
    with test_client.application.test_request_context():
        assert str(LegalService().acceptance_box()) == ""
        assert LegalService().acceptance_error(None) is None
