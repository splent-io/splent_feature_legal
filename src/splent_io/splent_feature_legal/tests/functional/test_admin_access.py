"""Only the panel's accounts edit the legal pages.

The admin screens only asked for a login, so any registered account could
add, change and delete the privacy policy, the terms and the rest, and the
sidebar offered the link to everyone. The published pages under /legal stay
open to everyone. Another feature can decide for these screens with an
access policy, and the sidebar link follows it.
"""

import re

import pytest
from flask import Flask
from flask_login import login_user

from splent_framework.db import db
from splent_framework.decorators.decorators import register_access_policy
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_legal import legal_bp
from splent_io.splent_feature_legal.models import LegalDocument, LegalDocumentVersion

PACKAGE = "splent_io.splent_feature_legal"

# What every feature's package name starts with. A view from such a package
# other than this one belongs to another feature, such as a refinement.
FEATURES = "splent_io.splent_feature_"


# What each admin POST leaves in the database, given the state before and
# after it (see _state) and the ids _content() created.
def _added(before, after, ids):
    added = [
        after["documents"][i]
        for i in set(after["documents"]) - set(before["documents"])
    ]
    return len(added) == 1 and added[0]["title"] == "Cookies"


def _renamed(before, after, ids):
    return after["documents"][ids["document_id"]]["title"] == "Renamed"


def _deleted(before, after, ids):
    return set(before["documents"]) - set(after["documents"]) == {ids["empty_id"]}


def _drafted(before, after, ids):
    added = set(after["versions"]) - set(before["versions"])
    return len(added) == 1 and after["versions"][added.pop()]["number"] is None


def _draft_changed(before, after, ids):
    return after["versions"][ids["draft_id"]]["texts"] == {"en": "<p>Changed.</p>"}


def _published(before, after, ids):
    return after["versions"][ids["draft_id"]]["number"] == 2


def _draft_deleted(before, after, ids):
    return set(before["versions"]) - set(after["versions"]) == {ids["draft_id"]}


# Every admin view, as (method, path, form, what an allowed account gets,
# what it changes). The paths take the ids _content() creates: a document
# with a published version and a draft, and a document with nothing
# published, which can be deleted.
ADMIN_ENDPOINTS = [
    ("GET", "/admin/legal", None, 200, None),
    ("GET", "/admin/legal/new", None, 200, None),
    ("POST", "/admin/legal/new", {"title": "Cookies"}, 302, _added),
    ("GET", "/admin/legal/{document_id}", None, 200, None),
    ("GET", "/admin/legal/{document_id}/edit", None, 200, None),
    (
        "POST",
        "/admin/legal/{document_id}/edit",
        {"title": "Renamed", "kind": "privacy"},
        302,
        _renamed,
    ),
    ("POST", "/admin/legal/{empty_id}/delete", {}, 302, _deleted),
    ("GET", "/admin/legal/{document_id}/versions/new", None, 200, None),
    (
        "POST",
        "/admin/legal/{document_id}/versions/new",
        {"content_en": "<p>New.</p>", "action": "save"},
        302,
        _drafted,
    ),
    ("GET", "/admin/legal/{document_id}/versions/{version_id}", None, 200, None),
    ("GET", "/admin/legal/{document_id}/versions/{draft_id}/edit", None, 200, None),
    (
        "POST",
        "/admin/legal/{document_id}/versions/{draft_id}/edit",
        {"content_en": "<p>Changed.</p>", "action": "save"},
        302,
        _draft_changed,
    ),
    (
        "POST",
        "/admin/legal/{document_id}/versions/{draft_id}/publish",
        {},
        302,
        _published,
    ),
    (
        "POST",
        "/admin/legal/{document_id}/versions/{draft_id}/delete",
        {},
        302,
        _draft_deleted,
    ),
]

# The name each id of ADMIN_ENDPOINTS takes in the route's rule.
RULE_PARAMETERS = {"empty_id": "document_id", "draft_id": "version_id"}

# Every other rule the blueprint serves, open to everyone, with an address
# that reaches it once _content() has run.
PUBLIC_ROUTES = {
    ("GET", "/legal/<slug>"): "/legal/privacy-policy",
    ("GET", "/legal/<slug>/versions"): "/legal/privacy-policy/versions",
    ("GET", "/legal/<slug>/versions/<int:number>"): "/legal/privacy-policy/versions/1",
    ("GET", "/legal/<subfolder>/<path:filename>"): "/legal/js/scripts.js",
}

# The pages any signed-in account opens: what it has to accept, and what it
# accepted. With nothing to accept, the first sends it on to the second.
SIGNED_IN_ROUTES = {
    ("GET", "/legal/accept"): ("/legal/accept", 302),
    ("POST", "/legal/accept"): ("/legal/accept", 302),
    ("GET", "/legal/accepted"): ("/legal/accepted", 200),
}

ALLOWED_ROLES = ("admin", "staff")


def _endpoint_id(endpoint):
    method, path, *_rest = endpoint
    return f"{method} {path}"


def _account(test_client, email, role):
    with test_client.application.app_context():
        user = UserRepository().create(
            email=email, password="analytical", active=True, role=role
        )
        return user.id


def _sign_in_as(test_client, user_id):
    with test_client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def _sign_in(test_client, role):
    _sign_in_as(test_client, _account(test_client, f"{role}-legal@example.com", role))


def _sidebar_link(test_client, user_id):
    from splent_io.splent_feature_legal.hooks import legal_admin_link

    with test_client.application.test_request_context():
        login_user(db.session.get(User, user_id))
        return legal_admin_link()


@pytest.fixture(autouse=True)
def _own_gate(no_access_policies):
    """Each test checks this feature's own gate, with no access policy.

    The policies other features registered at startup come back when the
    test ends, and a test that registers one does it inside this fixture.
    """


def _content(test_client):
    """A published document with a draft of its next version, a document
    with only a draft, and the ids the routes take."""
    from splent_io.splent_feature_legal.services import LegalService

    with test_client.application.app_context():
        service = LegalService()
        document = service.create_document("Privacy Policy", kind="privacy")
        version = service.save_draft(
            document, {"en": ("Privacy Policy", "<p>What we keep.</p>")}
        )
        service.publish(version)
        draft = service.save_draft(document, {"en": ("Privacy Policy", "<p>Next.</p>")})
        empty = service.create_document("Imprint", kind="imprint")
        service.save_draft(empty, {"en": ("Imprint", "<p>Not yet.</p>")})
        return {
            "document_id": document.id,
            "version_id": version.id,
            "draft_id": draft.id,
            "empty_id": empty.id,
        }


def _state(test_client):
    """Everything the admin views can change: documents and versions."""
    with test_client.application.app_context():
        db.session.expire_all()
        return {
            "documents": {
                d.id: {
                    "title": d.title,
                    "slug": d.slug,
                    "kind": d.kind,
                    "acceptance_required": d.acceptance_required,
                }
                for d in LegalDocument.query.all()
            },
            "versions": {
                v.id: {
                    "number": v.number,
                    "effective_at": v.effective_at,
                    "texts": {t.locale: t.content for t in v.texts},
                }
                for v in LegalDocumentVersion.query.all()
            },
        }


def _request(test_client, endpoint, ids):
    method, path, form, *_rest = endpoint
    url = path.format(**ids)
    if method == "GET":
        return test_client.get(url)
    return test_client.post(url, data=form or {})


def _served_routes(app):
    """(method, rule) for every rule this feature serves.

    A rule is the feature's when its endpoint is on the feature's blueprint
    or its view lives in the feature's package, so the blueprint's assets
    route, whose view is the framework's, is classified too. A view from
    another feature's package is left out even on this blueprint, because a
    refinement adds routes there through extends.routes and its own suite
    classifies them.
    """
    served = set()
    for rule in app.url_map.iter_rules():
        module = getattr(app.view_functions[rule.endpoint], "__module__", "") or ""
        own_module = module == PACKAGE or module.startswith(PACKAGE + ".")
        on_blueprint = rule.endpoint.startswith(f"{legal_bp.name}.")
        another_feature = module.startswith(FEATURES) and not own_module
        if (on_blueprint or own_module) and not another_feature:
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                served.add((method, rule.rule))
    return served


def test_every_route_is_classified(test_client):
    """A new route of any kind fails here until someone classifies it.

    An admin route joins ADMIN_ENDPOINTS, so its gate is tested. A page for
    any signed-in account joins SIGNED_IN_ROUTES, and any other route
    PUBLIC_ROUTES, so serving it to everyone is a decision.
    """
    gated = {
        (
            method,
            re.sub(
                r"\{(\w+)\}",
                lambda m: f"<int:{RULE_PARAMETERS.get(m[1], m[1])}>",
                path,
            ),
        )
        for method, path, *_rest in ADMIN_ENDPOINTS
    }
    assert all(rule.startswith("/admin") for _method, rule in gated)
    open_routes = set(PUBLIC_ROUTES) | set(SIGNED_IN_ROUTES)
    assert not any(rule.startswith("/admin") for _method, rule in open_routes)
    assert _served_routes(test_client.application) == gated | open_routes


def _bare_app():
    """An app with nothing but this blueprint.

    The tests that build one ask for the product's test_app first, so the
    feature's routes are on the blueprint before a second app registers it.
    Registered first, the blueprint would refuse the routes the product
    adds when it starts.
    """
    app = Flask(__name__)
    app.register_blueprint(legal_bp)
    return app


def _add_view(app, rule, endpoint, module):
    """Serve ``rule`` under ``endpoint`` with a view that ``module`` defines."""

    def view():
        return ""

    view.__module__ = module
    app.add_url_rule(rule, endpoint, view)


@pytest.mark.usefixtures("test_app")
def test_a_route_a_refinement_adds_is_left_to_its_own_suite():
    """A view of another feature's package on this blueprint is left out.

    Its endpoint is the blueprint's, and its package name starts the same
    way as this one, as a refinement's often does, so neither makes it this
    feature's. The feature's own routes stay in.
    """
    app = _bare_app()
    _add_view(
        app, "/legal-refined", f"{legal_bp.name}.refined", PACKAGE + "_refined.routes"
    )
    served = _served_routes(app)
    assert ("GET", "/legal-refined") not in served
    assert ("GET", "/legal/<slug>") in served


@pytest.mark.usefixtures("test_app")
def test_a_rule_counts_for_its_blueprint_or_for_its_package():
    """The other views on this blueprint and this package's views count.

    The blueprint's assets route serves this feature's files although its
    view is the framework's, and so would any view on the blueprint that no
    other feature brings. A view of this package registered under another
    blueprint's endpoint is still this feature's.
    """
    app = _bare_app()
    _add_view(app, "/legal-shared", f"{legal_bp.name}.shared", "splent_framework.views")
    _add_view(app, "/legal-elsewhere", "elsewhere.view", PACKAGE + ".routes")
    served = _served_routes(app)
    assert ("GET", f"/{legal_bp.name}/<subfolder>/<path:filename>") in served
    assert ("GET", "/legal-shared") in served
    assert ("GET", "/legal-elsewhere") in served


@pytest.mark.parametrize("route", sorted(PUBLIC_ROUTES), ids=" ".join)
def test_the_public_routes_open_without_an_account(test_client, route):
    _content(test_client)
    method, _rule = route
    response = test_client.open(PUBLIC_ROUTES[route], method=method)
    assert response.status_code == 200


@pytest.mark.parametrize("route", sorted(SIGNED_IN_ROUTES), ids=" ".join)
def test_the_signed_in_pages_ask_for_an_account(test_client, route):
    method, _rule = route
    url, _status = SIGNED_IN_ROUTES[route]
    response = test_client.open(url, method=method)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("route", sorted(SIGNED_IN_ROUTES), ids=" ".join)
def test_a_plain_account_opens_the_signed_in_pages(test_client, route):
    _sign_in(test_client, "user")
    method, _rule = route
    url, status = SIGNED_IN_ROUTES[route]
    response = test_client.open(url, method=method)
    assert response.status_code == status
    assert "/login" not in response.headers.get("Location", "")


@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_endpoint_id)
def test_anonymous_is_sent_to_log_in(test_client, endpoint):
    ids = _content(test_client)
    before = _state(test_client)
    response = _request(test_client, endpoint, ids)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert _state(test_client) == before


@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_endpoint_id)
def test_a_plain_account_is_refused(test_client, endpoint):
    ids = _content(test_client)
    _sign_in(test_client, "user")
    before = _state(test_client)
    response = _request(test_client, endpoint, ids)
    assert response.status_code == 403
    assert _state(test_client) == before


@pytest.mark.parametrize("role", ALLOWED_ROLES)
@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_endpoint_id)
def test_the_panel_roles_get_in(test_client, endpoint, role):
    _method, _path, _form, status, change = endpoint
    ids = _content(test_client)
    _sign_in(test_client, role)
    before = _state(test_client)
    response = _request(test_client, endpoint, ids)
    assert response.status_code == status
    after = _state(test_client)
    if change is None:
        assert after == before
    else:
        assert "/login" not in response.headers.get("Location", "")
        assert change(before, after, ids)


def test_a_plain_account_still_reads_a_published_page(test_client):
    _content(test_client)
    _sign_in(test_client, "user")
    response = test_client.get("/legal/privacy-policy")
    assert response.status_code == 200
    assert b"Privacy Policy" in response.data


def _sidebar_link_for(test_client, role):
    user_id = _account(test_client, f"sidebar-{role}-legal@example.com", role)
    return _sidebar_link(test_client, user_id)


def test_the_sidebar_link_is_hidden_from_a_plain_account(test_client):
    assert _sidebar_link_for(test_client, "user") == ""


@pytest.mark.parametrize("role", ALLOWED_ROLES)
def test_the_sidebar_link_is_shown_to_the_panel_roles(test_client, role):
    assert "/admin/legal" in _sidebar_link_for(test_client, role)


def test_an_access_policy_decides_for_the_screens_and_the_link(
    test_client, no_access_policies
):
    editor_id = _account(test_client, "editor-legal@example.com", "user")
    staff_id = _account(test_client, "staff-kept-out-legal@example.com", "staff")

    def legal_editors(user, endpoint, view_args):
        if user.id == editor_id:
            return True
        if user.id == staff_id:
            return False
        return None

    register_access_policy("legal.admin", legal_editors)

    # A plain account the policy lets in opens the screen and sees the link.
    assert "/admin/legal" in _sidebar_link(test_client, editor_id)
    _sign_in_as(test_client, editor_id)
    assert test_client.get("/admin/legal").status_code == 200

    # A staff account the policy refuses gets 403 and no link.
    assert _sidebar_link(test_client, staff_id) == ""
    _sign_in_as(test_client, staff_id)
    assert test_client.get("/admin/legal").status_code == 403
