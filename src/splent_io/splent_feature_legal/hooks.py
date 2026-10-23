from flask import render_template, request, url_for
from flask_babel import gettext as _
from sqlalchemy.exc import SQLAlchemyError

from splent_framework.db import db
from splent_framework.decorators.decorators import has_role
from splent_framework.hooks.template_hooks import register_template_hook
from splent_framework.services.service_locator import service_proxy
from splent_io.splent_feature_legal.routes import PANEL_ROLES

legal_service = service_proxy("LegalService")


def legal_footer_links():
    """One footer link per document with a version in force, privacy notice
    first, then terms, cookies, legal notice and the rest.

    Renders nothing when the tables are not there yet (fresh product before
    db:migrate) so the footer never takes the whole page down.
    """
    try:
        links = legal_service.footer_links()
    except SQLAlchemyError:
        db.session.rollback()
        return ""
    return render_template("hooks/footer_links.html", links=links)


def legal_admin_link():
    """Sidebar entry for the Legal pages management screen.

    Drawn for the accounts the screen lets in. Asking with the endpoint the
    link opens makes it follow an access policy another feature registers.
    """
    if not has_role(*PANEL_ROLES, endpoint="legal.admin_index"):
        return ""
    active = (
        "active"
        if request.endpoint and request.endpoint.startswith("legal.admin")
        else ""
    )
    return (
        f'<li class="sidebar-item {active}">'
        f'<a class="sidebar-link" href="{url_for("legal.admin_index")}">'
        '<i class="align-middle" data-feather="file-text"></i> '
        f'<span class="align-middle">{_("Legal pages")}</span>'
        "</a>"
        "</li>"
    )


register_template_hook("layout.footer", legal_footer_links)
# The same entry is in the menu registry (see _register_menu in __init__.py).
# This hook stays for one minor, for the shells that still render the slot
# instead of the registry.
register_template_hook("layout.authenticated_sidebar", legal_admin_link)
