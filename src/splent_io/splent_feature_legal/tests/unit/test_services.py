"""
Unit tests for splent_feature_legal.

Unit tests verify individual classes and functions in isolation.
External dependencies (DB, HTTP, other services) MUST be mocked.
These tests should be fast and have zero side effects.
"""

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from splent_io.splent_feature_legal.services import LegalService, effective_from


def _service_with_mock_repo():
    service = LegalService()
    service.repository = MagicMock()
    return service


def _version(id, document_id, number):
    return SimpleNamespace(
        id=id,
        document_id=document_id,
        number=number,
        document=SimpleNamespace(kind="terms"),
    )


def test_get_by_slug_calls_repo():
    service = _service_with_mock_repo()
    service.get_by_slug("privacy-policy")
    service.repository.get_by_slug.assert_called_once_with("privacy-policy")


def test_a_version_planned_for_a_later_day_starts_that_day():
    now = datetime(2026, 10, 23, 15, 30)
    assert effective_from(date(2026, 11, 1), now) == datetime(2026, 11, 1)


def test_a_version_is_never_in_force_before_it_is_published():
    """A day already past, or today, means the moment of publishing."""
    now = datetime(2026, 10, 23, 15, 30)
    assert effective_from(date(2026, 1, 1), now) == now
    assert effective_from(date(2026, 10, 23), now) == now
    assert effective_from(None, now) == now


def test_the_token_names_the_versions_in_a_fixed_order():
    versions = [_version(7, 1, 2), _version(3, 2, 1)]
    assert LegalService.acceptance_token(versions) == "3,7"
    assert LegalService.acceptance_token([]) == ""


def test_a_token_is_read_back_into_ids_and_junk_is_ignored():
    service = LegalService()
    assert service.ids_in_token("3,7") == [3, 7]
    assert service.ids_in_token(" 3 , x, ,-1,9") == [3, 9]
    assert service.ids_in_token("") == []
    assert service.ids_in_token(None) == []


@pytest.mark.usefixtures("test_app")
@pytest.mark.parametrize(
    "token, posted, counts",
    [
        ("", None, True),  # nothing to accept, nothing asked
        ("", "3", True),
        ("3,7", "3,7", True),
        ("3,7", "", False),  # the box was not ticked
        ("3,7", None, False),
        ("3,7", "3", False),  # the texts changed after the form was drawn
    ],
)
def test_what_a_posted_box_counts_for(test_app, token, posted, counts):
    with test_app.test_request_context():
        error = LegalService().acceptance_error(posted, token)
    assert (error is None) is counts


def _pending(to_accept, accepted, reaccept_between=False):
    service = _service_with_mock_repo()
    service.documents_to_accept = MagicMock(return_value=to_accept)
    service.repository.last_accepted_numbers.return_value = accepted
    service.repository.reacceptance_between.return_value = reaccept_between
    return service.pending_for(42)


def test_a_document_never_accepted_is_pending():
    terms = _version(10, 1, 1)
    assert _pending([terms], {}) == [terms]


def test_the_version_already_accepted_is_not_pending():
    terms = _version(10, 1, 3)
    assert _pending([terms], {1: 3}) == []


def test_a_later_version_is_pending_only_when_one_asks_again():
    terms = _version(10, 1, 3)
    assert _pending([terms], {1: 1}, reaccept_between=False) == []
    assert _pending([terms], {1: 1}, reaccept_between=True) == [terms]


def test_nothing_is_pending_when_nothing_is_to_be_accepted():
    service = _service_with_mock_repo()
    service.documents_to_accept = MagicMock(return_value=[])
    assert service.pending_for(42) == []
    service.repository.last_accepted_numbers.assert_not_called()
