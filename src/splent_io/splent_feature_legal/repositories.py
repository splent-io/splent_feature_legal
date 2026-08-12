from __future__ import annotations

from splent_io.splent_feature_legal.models import LegalPage
from splent_framework.repositories.BaseRepository import BaseRepository


class LegalRepository(BaseRepository):
    def __init__(self):
        super().__init__(LegalPage)

    def list_published(self) -> list[LegalPage]:
        return (
            LegalPage.query.filter_by(published=True)
            .order_by(LegalPage.title.asc())
            .all()
        )

    def get_by_slug(self, slug: str) -> LegalPage | None:
        return LegalPage.query.filter_by(slug=slug).first()

    def get_published_by_slug(self, slug: str) -> LegalPage | None:
        return LegalPage.query.filter_by(slug=slug, published=True).first()
