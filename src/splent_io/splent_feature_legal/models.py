"""The legal documents, their versions, and who accepted which.

A document (the privacy notice, the terms of use...) is a slug, a kind and a
title, and its words live in versions. A version is a draft until it is
published. Publishing gives it a number and the date it comes into force,
and from then on it never changes and is never deleted: correcting a typo
is a new version, so what a page said on a given day, and what each account
accepted, can always be shown again. Each version holds one text per
language.

A document whose acceptance is required is asked for at sign-up, and again
when a version that requires it comes into force. Each acceptance records
the account, the version and how it was given.
"""

from datetime import datetime, timezone

from sqlalchemy import event, inspect

from splent_framework.db import db

#: The kinds of document, in the order the footer lists them.
KINDS = ("privacy", "terms", "cookies", "imprint", "other")


def utcnow() -> datetime:
    """Now, in UTC and without a zone, as the columns store it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PublishedVersionIsFinal(RuntimeError):
    """A published version, or one of its texts, was about to change.

    A published version is the record of what the site said, so it is never
    edited and never deleted. A change is a new version.
    """


class LegalDocument(db.Model):
    """A legal document, served at /legal/<slug> in the version in force."""

    __tablename__ = "legal_document"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(255), nullable=False, unique=True, index=True)
    kind = db.Column(db.String(32), nullable=False, default="other")
    # The panel's name for it, and the page title when a text has none.
    title = db.Column(db.String(255), nullable=False)
    # Asked at sign-up, and again when a version that requires it comes
    # into force.
    acceptance_required = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    versions = db.relationship(
        "LegalDocumentVersion",
        back_populates="document",
        order_by="LegalDocumentVersion.id",
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"LegalDocument<{self.slug}>"


class LegalDocumentVersion(db.Model):
    """One version of a document: a draft, or a published and final one."""

    __tablename__ = "legal_document_version"
    __table_args__ = (
        db.UniqueConstraint("document_id", "number", name="uq_legal_version_number"),
    )

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(
        db.Integer, db.ForeignKey("legal_document.id"), nullable=False, index=True
    )
    # 1, 2, 3... per document, given when the version is published. A draft
    # has none.
    number = db.Column(db.Integer, nullable=True)
    change_summary = db.Column(db.Text, nullable=False, default="")
    # When it comes into force. A draft may carry the date it is meant for,
    # and publishing never sets it in the past.
    effective_at = db.Column(db.DateTime, nullable=True)
    # Whoever accepted an earlier version is asked again once this one is
    # in force.
    requires_reacceptance = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    published_at = db.Column(db.DateTime, nullable=True)
    # The account that published it. A plain id: legal does not depend on
    # the accounts table to migrate.
    published_by_id = db.Column(db.Integer, nullable=True)

    document = db.relationship("LegalDocument", back_populates="versions")
    texts = db.relationship(
        "LegalDocumentText",
        back_populates="version",
        order_by="LegalDocumentText.locale",
        cascade="all, delete-orphan",
    )

    @property
    def is_draft(self) -> bool:
        return self.published_at is None

    def in_force(self, at: datetime | None = None) -> bool:
        """Whether it is published and its date has come (not whether a
        later version has replaced it)."""
        at = at or utcnow()
        return not self.is_draft and self.effective_at <= at

    def text(self, locale: str | None, default_locale: str | None = None):
        """The text in ``locale``, else in ``default_locale``, else any."""
        by_locale = {t.locale: t for t in self.texts}
        for code in (locale, default_locale):
            if code and code in by_locale:
                return by_locale[code]
        return self.texts[0] if self.texts else None

    def __repr__(self):
        label = f"v{self.number}" if self.number else f"draft {self.id}"
        return f"LegalDocumentVersion<{self.document_id} {label}>"


class LegalDocumentText(db.Model):
    """What a version says, in one language."""

    __tablename__ = "legal_document_text"
    __table_args__ = (
        db.UniqueConstraint("version_id", "locale", name="uq_legal_text_locale"),
    )

    id = db.Column(db.Integer, primary_key=True)
    version_id = db.Column(
        db.Integer,
        db.ForeignKey("legal_document_version.id"),
        nullable=False,
        index=True,
    )
    locale = db.Column(db.String(16), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False, default="")  # rich text / HTML

    version = db.relationship("LegalDocumentVersion", back_populates="texts")

    def __repr__(self):
        return f"LegalDocumentText<{self.version_id} {self.locale}>"


class LegalAcceptance(db.Model):
    """An account accepted a version of a document."""

    __tablename__ = "legal_acceptance"
    __table_args__ = (
        db.UniqueConstraint("user_id", "version_id", name="uq_legal_acceptance"),
    )

    id = db.Column(db.Integer, primary_key=True)
    # A plain id, like published_by_id. The rows go with the account, on
    # auth's user-deleting (see signals.py).
    user_id = db.Column(db.Integer, nullable=False, index=True)
    version_id = db.Column(
        db.Integer,
        db.ForeignKey("legal_document_version.id"),
        nullable=False,
        index=True,
    )
    accepted_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # How it was given: signup, prompt (the acceptance page, for a document
    # the account had never accepted), reaccept (the same page, after a
    # version asked again), or the name another feature passes (orcid,
    # github...).
    channel = db.Column(db.String(32), nullable=False)

    version = db.relationship("LegalDocumentVersion")

    def __repr__(self):
        return f"LegalAcceptance<user={self.user_id} version={self.version_id}>"


# ── Published versions are final ─────────────────────────────────────────
#
# Checked on the flush, so no code path (the panel, a seeder, the admin
# feature's generic CRUD, a shell) can rewrite or remove what was published.


def _was_published(version) -> bool:
    """Whether ``version`` was already published before this flush."""
    if version is None:
        return False
    state = inspect(version)
    if state.pending:
        return False
    history = state.attrs.published_at.history
    if history.deleted:
        return history.deleted[0] is not None
    return version.published_at is not None and not history.added


def _changed_columns(target) -> bool:
    state = inspect(target)
    return any(
        state.attrs[column.key].history.has_changes()
        for column in state.mapper.column_attrs
    )


@event.listens_for(LegalDocumentVersion, "before_update")
def _published_version_is_not_edited(mapper, connection, target):
    if _was_published(target) and _changed_columns(target):
        raise PublishedVersionIsFinal(
            f"Version {target.number} of document {target.document_id} is "
            "published and cannot change. Publish a new version instead."
        )


@event.listens_for(LegalDocumentVersion, "before_delete")
def _published_version_is_not_deleted(mapper, connection, target):
    if _was_published(target):
        raise PublishedVersionIsFinal(
            f"Version {target.number} of document {target.document_id} is "
            "published and is never deleted."
        )


@event.listens_for(LegalDocumentText, "before_insert")
@event.listens_for(LegalDocumentText, "before_update")
@event.listens_for(LegalDocumentText, "before_delete")
def _published_text_is_final(mapper, connection, target):
    if _was_published(target.version):
        raise PublishedVersionIsFinal(
            f"The texts of version {target.version.number} of document "
            f"{target.version.document_id} are published and cannot change."
        )
