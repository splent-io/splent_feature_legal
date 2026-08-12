from splent_io.splent_feature_legal.repositories import LegalRepository
from splent_framework.services.BaseService import BaseService


class LegalService(BaseService):
    def __init__(self):
        super().__init__(LegalRepository())

    def list_published(self):
        return self.repository.list_published()

    def get_by_slug(self, slug: str):
        return self.repository.get_by_slug(slug)

    def get_published_by_slug(self, slug: str):
        return self.repository.get_published_by_slug(slug)
