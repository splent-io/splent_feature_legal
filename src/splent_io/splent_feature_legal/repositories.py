from __future__ import annotations

from datetime import datetime

from sqlalchemy import func

from splent_io.splent_feature_legal.models import (
    LegalAcceptance,
    LegalDocument,
    LegalDocumentVersion,
)
from splent_framework.repositories.BaseRepository import BaseRepository


class LegalRepository(BaseRepository):
    def __init__(self):
        super().__init__(LegalDocument)

    # ── Documents ────────────────────────────────────────────────────────

    def all_documents(self) -> list[LegalDocument]:
        return LegalDocument.query.order_by(LegalDocument.title.asc()).all()

    def get_by_slug(self, slug: str) -> LegalDocument | None:
        return LegalDocument.query.filter_by(slug=slug).first()

    def slug_taken(self, slug: str, exclude_id: int | None = None) -> bool:
        query = LegalDocument.query.filter_by(slug=slug)
        if exclude_id:
            query = query.filter(LegalDocument.id != exclude_id)
        return query.first() is not None

    # ── Versions ─────────────────────────────────────────────────────────

    def versions_in_force(
        self, at: datetime, acceptance_required: bool | None = None
    ) -> list[LegalDocumentVersion]:
        """The version in force of every document that has one at ``at``.

        That is the published version with the highest number among those
        whose date has come, one per document.
        """
        latest = (
            self.session.query(
                LegalDocumentVersion.document_id,
                func.max(LegalDocumentVersion.number).label("number"),
            )
            .filter(
                LegalDocumentVersion.published_at.isnot(None),
                LegalDocumentVersion.effective_at <= at,
            )
            .group_by(LegalDocumentVersion.document_id)
            .subquery()
        )
        query = (
            LegalDocumentVersion.query.join(
                latest,
                (LegalDocumentVersion.document_id == latest.c.document_id)
                & (LegalDocumentVersion.number == latest.c.number),
            )
            .join(LegalDocument)
            .order_by(LegalDocument.id.asc())
        )
        if acceptance_required is not None:
            query = query.filter(
                LegalDocument.acceptance_required.is_(acceptance_required)
            )
        return query.all()

    def published_versions(self, document_id: int) -> list[LegalDocumentVersion]:
        """Every published version, scheduled ones included, newest first."""
        return (
            LegalDocumentVersion.query.filter(
                LegalDocumentVersion.document_id == document_id,
                LegalDocumentVersion.published_at.isnot(None),
            )
            .order_by(LegalDocumentVersion.number.desc())
            .all()
        )

    def published_version(
        self, document_id: int, number: int
    ) -> LegalDocumentVersion | None:
        return LegalDocumentVersion.query.filter(
            LegalDocumentVersion.document_id == document_id,
            LegalDocumentVersion.number == number,
            LegalDocumentVersion.published_at.isnot(None),
        ).first()

    def drafts(self, document_id: int) -> list[LegalDocumentVersion]:
        return (
            LegalDocumentVersion.query.filter(
                LegalDocumentVersion.document_id == document_id,
                LegalDocumentVersion.published_at.is_(None),
            )
            .order_by(LegalDocumentVersion.id.asc())
            .all()
        )

    def get_version(self, version_id: int) -> LegalDocumentVersion | None:
        return self.session.get(LegalDocumentVersion, version_id)

    def latest_to_come_into_force(
        self, document_id: int
    ) -> LegalDocumentVersion | None:
        """The published version with the latest day of coming into force:
        a scheduled one when there is one, else the one in force."""
        return (
            LegalDocumentVersion.query.filter(
                LegalDocumentVersion.document_id == document_id,
                LegalDocumentVersion.published_at.isnot(None),
            )
            .order_by(
                LegalDocumentVersion.effective_at.desc(),
                LegalDocumentVersion.number.desc(),
            )
            .first()
        )

    def last_number(self, document_id: int) -> int:
        number = (
            self.session.query(func.max(LegalDocumentVersion.number))
            .filter(LegalDocumentVersion.document_id == document_id)
            .scalar()
        )
        return number or 0

    def reacceptance_between(self, document_id: int, after: int, upto: int) -> bool:
        """Whether a published version numbered in (after, upto] asks for
        acceptance again."""
        return (
            LegalDocumentVersion.query.filter(
                LegalDocumentVersion.document_id == document_id,
                LegalDocumentVersion.published_at.isnot(None),
                LegalDocumentVersion.number > after,
                LegalDocumentVersion.number <= upto,
                LegalDocumentVersion.requires_reacceptance.is_(True),
            ).first()
            is not None
        )

    # ── Acceptances ──────────────────────────────────────────────────────

    def last_accepted_numbers(self, user_id: int) -> dict[int, int]:
        """{document id: highest version number the account accepted}."""
        rows = (
            self.session.query(
                LegalDocumentVersion.document_id,
                func.max(LegalDocumentVersion.number),
            )
            .join(
                LegalAcceptance, LegalAcceptance.version_id == LegalDocumentVersion.id
            )
            .filter(LegalAcceptance.user_id == user_id)
            .group_by(LegalDocumentVersion.document_id)
            .all()
        )
        return {document_id: number for document_id, number in rows}

    def accepted_version_ids(self, user_id: int) -> set[int]:
        rows = (
            self.session.query(LegalAcceptance.version_id)
            .filter(LegalAcceptance.user_id == user_id)
            .all()
        )
        return {version_id for (version_id,) in rows}

    def acceptance_counts(self, document_id: int) -> dict[int, int]:
        """{version id: how many accounts accepted it} for a document."""
        rows = (
            self.session.query(
                LegalAcceptance.version_id, func.count(LegalAcceptance.id)
            )
            .join(LegalDocumentVersion)
            .filter(LegalDocumentVersion.document_id == document_id)
            .group_by(LegalAcceptance.version_id)
            .all()
        )
        return {version_id: count for version_id, count in rows}

    def acceptances_of(self, user_id: int) -> list[LegalAcceptance]:
        return (
            LegalAcceptance.query.filter_by(user_id=user_id)
            .order_by(LegalAcceptance.accepted_at.asc(), LegalAcceptance.id.asc())
            .all()
        )
