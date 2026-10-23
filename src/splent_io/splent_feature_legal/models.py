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

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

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
    # The lists the features declared when it was published (registry.py),
    # in each language of the product: {"third_parties": {locale: [...]}}
    # for a privacy notice, {"cookies": {locale: [...]}} for a cookie
    # policy. Part of what the version says, so final with the rest. None
    # for a draft, for a kind that lists nothing, and for a version carried
    # over from 0.2, which listed nothing.
    lists = db.Column(db.JSON, nullable=True)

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
# Checked against what the database holds, not against what the session
# remembers: an object whose attributes were expired by a commit, or a text
# added by its version_id alone (the admin feature's generic CRUD builds
# records that way), has no history to tell. Within one flush the versions
# are written before their texts, so a text changed in the flush that
# publishes its version is refused too: what is published is what was saved.
#
# A bulk UPDATE, DELETE or INSERT through the ORM never reaches these
# listeners, so it is refused for versions and texts altogether. SQL sent to
# the connection past the ORM is out of the models' reach.


def _published_row(connection, version_ids):
    """(id, number, document_id) of the first of ``version_ids`` that the
    database holds as published, or None."""
    version_ids = {i for i in version_ids if i is not None}
    if not version_ids:
        return None
    table = LegalDocumentVersion.__table__
    return connection.execute(
        select(table.c.id, table.c.number, table.c.document_id).where(
            table.c.id.in_(version_ids), table.c.published_at.isnot(None)
        )
    ).first()


def _identity(target):
    identity = inspect(target).identity
    return identity[0] if identity else None


def _changed_columns(target) -> bool:
    # history never loads an expired attribute: one set without being read
    # counts as changed.
    state = inspect(target)
    return any(
        state.attrs[column.key].history.has_changes()
        for column in state.mapper.column_attrs
    )


def _text_version_ids(connection, target) -> set:
    """The versions a text belongs to: the one stored, and the one it is
    being given, by id or by the relationship."""
    state = inspect(target)
    ids = {state.dict.get("version_id")}
    version = state.dict.get("version")
    if version is not None:
        ids.add(_identity(version))
    text_id = _identity(target)
    if text_id is not None:
        table = LegalDocumentText.__table__
        ids.add(
            connection.scalar(select(table.c.version_id).where(table.c.id == text_id))
        )
    return ids


def _refuse(row, what):
    raise PublishedVersionIsFinal(
        f"Version {row.number} of document {row.document_id} is published "
        f"and {what}. Publish a new version instead."
    )


@event.listens_for(LegalDocumentVersion, "before_update")
def _published_version_is_not_edited(mapper, connection, target):
    if not _changed_columns(target):
        return
    row = _published_row(connection, {_identity(target)})
    if row is not None:
        _refuse(row, "cannot change")


@event.listens_for(LegalDocumentVersion, "before_delete")
def _published_version_is_not_deleted(mapper, connection, target):
    row = _published_row(connection, {_identity(target)})
    if row is not None:
        _refuse(row, "is never deleted")


@event.listens_for(LegalDocumentText, "before_update")
def _published_text_is_not_edited(mapper, connection, target):
    if not _changed_columns(target):
        return
    row = _published_row(connection, _text_version_ids(connection, target))
    if row is not None:
        _refuse(row, "its texts cannot change")


@event.listens_for(LegalDocumentText, "before_insert")
@event.listens_for(LegalDocumentText, "before_delete")
def _published_text_is_final(mapper, connection, target):
    row = _published_row(connection, _text_version_ids(connection, target))
    if row is not None:
        _refuse(row, "its texts cannot change")


_FINAL_MODELS = (LegalDocumentVersion, LegalDocumentText)


@event.listens_for(Session, "do_orm_execute")
def _no_bulk_writes_to_versions(state):
    if not (state.is_insert or state.is_update or state.is_delete):
        return
    if any(mapper.class_ in _FINAL_MODELS for mapper in state.all_mappers):
        raise PublishedVersionIsFinal(
            "Legal versions and their texts are not written with bulk "
            "statements, which skip the check that keeps a published version "
            "final. Load them and change them one by one."
        )
