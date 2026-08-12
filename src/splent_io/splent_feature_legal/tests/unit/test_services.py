"""
Unit tests for splent_feature_legal.

Unit tests verify individual classes and functions in isolation.
External dependencies (DB, HTTP, other services) MUST be mocked.
These tests should be fast and have zero side effects.
"""

from unittest.mock import MagicMock

from splent_io.splent_feature_legal.services import LegalService


def _service_with_mock_repo():
    service = LegalService()
    service.repository = MagicMock()
    return service


def test_list_published_calls_repo():
    service = _service_with_mock_repo()
    service.list_published()
    service.repository.list_published.assert_called_once_with()


def test_get_by_slug_calls_repo():
    service = _service_with_mock_repo()
    service.get_by_slug("privacy-policy")
    service.repository.get_by_slug.assert_called_once_with("privacy-policy")


def test_get_published_by_slug_calls_repo():
    service = _service_with_mock_repo()
    service.get_published_by_slug("privacy-policy")
    service.repository.get_published_by_slug.assert_called_once_with(
        "privacy-policy"
    )
