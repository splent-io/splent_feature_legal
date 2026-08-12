"""
Functional tests for splent_feature_legal.

Functional tests use Flask's test client to exercise full HTTP
request/response cycles (GET, POST, redirects, rendered HTML).
"""

from splent_framework.db import db

from splent_io.splent_feature_legal.models import LegalPage


def _create_page(app, slug="privacy-policy", published=True):
    with app.app_context():
        page = LegalPage(
            slug=slug,
            title="Privacy Policy",
            content="<p><strong>Data Controller.</strong> DIVERSO LAB.</p>",
            published=published,
        )
        db.session.add(page)
        db.session.commit()


def test_page_renders_seeded_content(test_client):
    """A published legal page is served with its title and HTML content."""
    _create_page(test_client.application)
    response = test_client.get("/legal/privacy-policy")
    assert response.status_code == 200
    assert b"Privacy Policy" in response.data
    assert b"<strong>Data Controller.</strong>" in response.data


def test_unknown_page_returns_404(test_client):
    """An unknown slug returns 404."""
    response = test_client.get("/legal/does-not-exist")
    assert response.status_code == 404


def test_unpublished_page_is_hidden(test_client):
    """An unpublished legal page is not served publicly."""
    _create_page(test_client.application, slug="terms", published=False)
    response = test_client.get("/legal/terms")
    assert response.status_code == 404


def test_admin_index_requires_login(test_client):
    """The admin screen is behind login (302 to the login page)."""
    response = test_client.get("/admin/legal")
    assert response.status_code == 302
