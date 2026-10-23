"""The panel's entry in the application shell's menu registry.

legal registers it in the Administration section without naming any roles,
so it takes the ones role_required gives the panel and shows to exactly the
accounts the panel lets in, as the sidebar hook does.
"""

import pytest
from flask_login import login_user

from splent_framework.db import db
from splent_framework.nav.menu_registry import get_menu_items, menu
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository


@pytest.fixture(autouse=True)
def _own_gate(no_access_policies):
    """The panel's own roles decide, with no access policy."""


def test_the_entry_opens_the_panel_from_the_administration_section(test_app):
    (item,) = [item for item in get_menu_items() if item.key == "legal_admin"]
    assert item.endpoint == "legal.admin_index"
    assert item.section == "admin"
    assert item.roles is None


@pytest.mark.parametrize(
    "role, shown", [("admin", True), ("staff", True), ("user", False)]
)
def test_the_entry_shows_to_the_accounts_the_panel_lets_in(test_client, role, shown):
    app = test_client.application
    with app.app_context():
        user = UserRepository().create(
            email=f"menu-{role}-legal@example.com",
            password="analytical",
            active=True,
            role=role,
        )
        user_id = user.id
    with app.test_request_context("/admin/legal"):
        login_user(db.session.get(User, user_id))
        keys = [entry["key"] for entry in menu("admin")]
    assert ("legal_admin" in keys) is shown
