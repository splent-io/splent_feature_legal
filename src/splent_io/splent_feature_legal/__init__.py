import importlib
from datetime import timedelta

from flask import current_app, jsonify, redirect, request, session, url_for
from flask_babel import gettext as _
from flask_babel import lazy_gettext as _l
from flask_babel import ngettext
from flask_login import current_user
from sqlalchemy.exc import SQLAlchemyError

from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.db import db
from splent_framework.nav.menu_registry import register_menu_item
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_legal.registry import gate_exemptions, register_cookie
from splent_io.splent_feature_legal.services import ACCEPTANCE_FIELD, LegalService

legal_bp = create_blueprint(__name__)

#: Where the acceptance box goes on the sign-up form: last, after the
#: password (200) and the fields other features add without an order (300).
SIGNUP_ACCEPTANCE_ORDER = 900

_SIGNUP_FORMS = "splent_io.splent_feature_signup.forms"

# What an account with something to accept may always open: legal's own
# pages, where it reads and accepts, the way out, and the files every page
# loads. A feature adds its own with registry.register_gate_exemption, and a
# product with LEGAL_GATE_OPEN_ENDPOINTS.
_GATE_OPEN_ENDPOINTS = frozenset(
    {
        "legal.page",
        "legal.versions",
        "legal.version",
        "legal.accept",
        "legal.accepted",
        "auth.logout",
        "static",
    }
)

# The session key that remembers, per account, the versions it was last
# found to have accepted, so a page costs one query while nothing changes.
_GATE_SESSION_KEY = "_legal_accepted"


def init_feature(app):
    register_service(app, "LegalService", LegalService)
    _ask_for_acceptance_at_signup()
    _declare_the_session_cookie()
    _register_menu()
    app.before_request(_acceptance_gate)


def inject_context_vars(app):
    return {}


# ── Sign-up ──────────────────────────────────────────────────────────────


def _signup_forms():
    """signup's forms module, or None when the product has no signup.

    Imported by name: signup is optional for legal, and an import statement
    would make it a requirement of the contract.
    """
    try:
        return importlib.import_module(_SIGNUP_FORMS)
    except ModuleNotFoundError as e:
        if e.name and _SIGNUP_FORMS.startswith(e.name):
            return None
        raise


def _ask_for_acceptance_at_signup():
    """The acceptance box on the sign-up form, when the product has one.

    The box lists the version in force of every document whose acceptance
    is required, and draws nothing while there is none. Its value travels
    on user-registered, where signals.py records the acceptance. A signup
    older than its field registry (0.2.0 and before) has no
    register_signup_field: its accounts then meet the acceptance page on
    their first request instead (see _acceptance_gate).
    """
    forms = _signup_forms()
    if forms is None:
        return
    register = getattr(forms, "register_signup_field", None)
    if register is None:
        return
    from splent_io.splent_feature_legal.forms import LegalAcceptanceField

    register(ACCEPTANCE_FIELD, LegalAcceptanceField(), order=SIGNUP_ACCEPTANCE_ORDER)


# ── The cookie every product sets ────────────────────────────────────────


def _session_cookie_name():
    # Read when the cookie list is drawn: a session feature may rename the
    # cookie in its own configuration, after legal has loaded.
    return current_app.config.get("SESSION_COOKIE_NAME") or "session"


def _session_cookie_duration():
    config = current_app.config
    if not config.get("SESSION_PERMANENT", True):
        return _("Until you close the browser")
    lifetime = config.get("PERMANENT_SESSION_LIFETIME") or timedelta(days=31)
    if not isinstance(lifetime, timedelta):
        lifetime = timedelta(seconds=int(lifetime))
    days = max(lifetime.days, 1)
    return ngettext("%(num)d day", "%(num)d days", days)


def _declare_the_session_cookie():
    """The framework's session cookie, which every product sets.

    The framework cannot declare it here, since legal is optional, so legal
    declares it on the framework's behalf. A feature that sets more cookies
    declares its own.
    """
    register_cookie(
        _session_cookie_name,
        category="necessary",
        purpose=_l(
            "Keeps your session: whether you are signed in, the language you "
            "chose and the token that protects the forms you send."
        ),
        duration=_session_cookie_duration,
        feature="splent_framework",
    )


# ── The panel's entry ────────────────────────────────────────────────────


def _register_menu():
    """The legal documents' entry in the Administration section.

    No roles here: the entry takes the ones role_required gives the panel
    (routes.PANEL_ROLES), and an access policy for legal.admin decides it
    as it decides the screens. The layout.authenticated_sidebar hook in
    hooks.py draws the same entry for the shells that still render slots;
    it stays for one minor, and a shell draws one or the other.
    """
    register_menu_item(
        "legal_admin",
        _l("Legal pages"),
        endpoint="legal.admin_index",
        icon="file-text",
        section="admin",
        order=70,
        match="legal.admin",
    )


# ── Acceptance before going on ───────────────────────────────────────────


def _wants_json() -> bool:
    if request.path.startswith("/api/") or request.is_json:
        return True
    best = request.accept_mimetypes.best_match(["text/html", "application/json"])
    return best == "application/json"


def _gate_open(endpoint: str) -> bool:
    return (
        endpoint in _GATE_OPEN_ENDPOINTS
        or endpoint.endswith(".static")
        or endpoint.endswith(".assets")
        or endpoint in gate_exemptions()
        or endpoint in (current_app.config.get("LEGAL_GATE_OPEN_ENDPOINTS") or ())
    )


def _acceptance_gate():
    """Send a signed-in account with something to accept to accept it.

    Something to accept is a document whose acceptance is required and that
    the account never accepted, or one with a version in force that asks for
    acceptance again (LegalService.pending_for). A page asks the acceptance
    page first, and comes back afterwards. A request for JSON (the API) gets
    403 with the address of that page. The pages listed in _GATE_OPEN_ENDPOINTS,
    the ones the features keep open (register_gate_exemption) and the ones
    in LEGAL_GATE_OPEN_ENDPOINTS stay open. LEGAL_ACCEPTANCE_GATE = false
    turns this off, for a product that asks only at sign-up.
    """
    if not current_app.config.get("LEGAL_ACCEPTANCE_GATE", True):
        return None
    endpoint = request.endpoint or ""
    if not endpoint or _gate_open(endpoint):
        return None
    if not current_user.is_authenticated:
        return None
    service = LegalService()
    try:
        token = service.current_token()
        if not token:
            return None
        remembered = f"{current_user.id}:{token}"
        if session.get(_GATE_SESSION_KEY) == remembered:
            return None
        pending = service.pending_for(current_user.id)
    except SQLAlchemyError:
        # The tables are not there yet (a product before db:migrate): no
        # page is held back for them.
        db.session.rollback()
        return None
    if not pending:
        session[_GATE_SESSION_KEY] = remembered
        return None
    next_url = request.full_path if request.method == "GET" else request.path
    accept_url = url_for("legal.accept", next=next_url.rstrip("?"))
    if _wants_json():
        response = jsonify(
            {
                "error": "legal_acceptance_required",
                "message": _(
                    "The legal texts of this site changed. Accept them to go on."
                ),
                "accept_url": url_for("legal.accept", _external=True),
            }
        )
        response.status_code = 403
        return response
    return redirect(accept_url)
