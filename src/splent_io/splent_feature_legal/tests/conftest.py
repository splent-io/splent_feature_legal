import pytest

from splent_framework.fixtures.fixtures import *  # noqa: F401,F403


@pytest.fixture
def legal_registry():
    """The third parties and cookies registry, emptied for the test and
    given back as the product left it when the test ends."""
    from splent_io.splent_feature_legal import registry

    parties, cookies = dict(registry._third_parties), dict(registry._cookies)
    registry.clear_registry()
    yield registry
    registry.clear_registry()
    registry._third_parties.update(parties)
    registry._cookies.update(cookies)
