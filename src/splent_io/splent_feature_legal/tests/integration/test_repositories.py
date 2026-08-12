"""
Integration tests for splent_feature_legal.

Integration tests exercise services and repositories against a real
test database.  They verify that queries, transactions and model
relationships work correctly — without going through HTTP.
"""

from splent_framework.db import db

from splent_io.splent_feature_legal.models import LegalPage
from splent_io.splent_feature_legal.repositories import LegalRepository


def test_published_filtering(test_client):
    """list_published and get_published_by_slug ignore unpublished pages."""
    with test_client.application.app_context():
        db.session.add(
            LegalPage(slug="privacy-policy", title="Privacy Policy", published=True)
        )
        db.session.add(LegalPage(slug="terms", title="Terms", published=False))
        db.session.commit()

        repo = LegalRepository()
        assert [p.slug for p in repo.list_published()] == ["privacy-policy"]
        assert repo.get_published_by_slug("privacy-policy") is not None
        assert repo.get_published_by_slug("terms") is None
        assert repo.get_by_slug("terms") is not None
