"""Versioned legal documents, their texts per language, and who accepted which.

legal_page kept one editable text per page. Editing overwrote it, and its
'Last updated' date moved with every typo fixed, so nobody could tell what
a page said on a given day or what an account had agreed to. It becomes:

- legal_document: the page itself (slug, kind, title, and whether sign-up
  asks for it).
- legal_document_version: a draft, or a published version with its number,
  the date it comes into force and the lists of third parties or cookies
  it was published with. A published one is final.
- legal_document_text: what a version says, one row per language.
- legal_acceptance: an account accepted a version, when and how.

Each page carries over as a document. A published page becomes its version
1, in force since the page was last updated, with the page's text in the
product's default language and no list (legal_page had none). Its text is
carried over as it is, whoever wrote it: a page that should not stay in
force is removed from legal_page before upgrading. An unpublished one
becomes a draft. The kind is read from the slugs the catalogue seeds and
the usual names in English and Spanish (privacy-policy and
politica-de-privacidad are the privacy notice), and any other page is
'other', for the panel to set. Sign-up asks for none of them until the
panel says so.
A page whose slug is now one of legal's own paths (/legal/accept,
/legal/accepted) gets '-page' appended, or it could not be reached.

The downgrade puts legal_page back with the text of each document's version
in force, or of its latest draft (unpublished) when none is. legal_page
cannot hold the rest (the earlier and the scheduled versions, the other
languages, the lists, the acceptances, which are the proof of consent), so
the four tables are kept, renamed with an _archive suffix
(legal_acceptance_archive...), or _archive_2 and on when an earlier
downgrade took that name. Nothing is deleted: whoever runs the downgrade
drops the archive once it is no longer needed. Only a database that never
had a version drops them.

Revision ID: legal0002_versioned_documents
Revises: eb7ad7d27094
"""

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op
from flask import current_app, has_app_context

revision = "legal0002_versioned_documents"
down_revision = "eb7ad7d27094"
branch_labels = None
depends_on = None

# The kind each well-known slug stands for.
KIND_BY_SLUG = {
    "privacy-policy": "privacy",
    "privacy-notice": "privacy",
    "privacy": "privacy",
    "terms": "terms",
    "terms-of-use": "terms",
    "terms-and-conditions": "terms",
    "cookies": "cookies",
    "cookie-policy": "cookies",
    "legal-notice": "imprint",
    "imprint": "imprint",
    "politica-de-privacidad": "privacy",
    "aviso-de-privacidad": "privacy",
    "privacidad": "privacy",
    "condiciones-de-uso": "terms",
    "terminos-de-uso": "terms",
    "terminos-y-condiciones": "terms",
    "politica-de-cookies": "cookies",
    "aviso-legal": "imprint",
}

# The paths of legal's own pages under /legal/, which a document's slug
# would collide with.
RESERVED_SLUGS = ("accept", "accepted")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _default_locale():
    if has_app_context():
        return current_app.config.get("BABEL_DEFAULT_LOCALE") or "en"
    return "en"


def _create_tables():
    op.create_table(
        "legal_document",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("acceptance_required", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_legal_document_slug"), "legal_document", ["slug"], unique=True
    )
    op.create_table(
        "legal_document_version",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=False),
        sa.Column("effective_at", sa.DateTime(), nullable=True),
        sa.Column("requires_reacceptance", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("published_by_id", sa.Integer(), nullable=True),
        sa.Column("lists", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["legal_document.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "number", name="uq_legal_version_number"),
    )
    op.create_index(
        op.f("ix_legal_document_version_document_id"),
        "legal_document_version",
        ["document_id"],
        unique=False,
    )
    op.create_table(
        "legal_document_text",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("locale", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["version_id"], ["legal_document_version.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_id", "locale", name="uq_legal_text_locale"),
    )
    op.create_index(
        op.f("ix_legal_document_text_version_id"),
        "legal_document_text",
        ["version_id"],
        unique=False,
    )
    op.create_table(
        "legal_acceptance",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["version_id"], ["legal_document_version.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "version_id", name="uq_legal_acceptance"),
    )
    op.create_index(
        op.f("ix_legal_acceptance_user_id"),
        "legal_acceptance",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_legal_acceptance_version_id"),
        "legal_acceptance",
        ["version_id"],
        unique=False,
    )


# The tables this revision creates, the referencing ones first.
TABLES = (
    "legal_acceptance",
    "legal_document_text",
    "legal_document_version",
    "legal_document",
)


def _drop_tables():
    # Whole tables, the referencing ones first: MariaDB refuses to drop an
    # index a foreign key still needs, and a table takes its indexes along.
    for table in TABLES:
        op.drop_table(table)


def archive_suffix(taken):
    """The first of _archive, _archive_2... that no table in ``taken`` uses
    yet for any of TABLES."""
    suffix, n = "_archive", 2
    while any(f"{table}{suffix}" in taken for table in TABLES):
        suffix, n = f"_archive_{n}", n + 1
    return suffix


def _archive_tables(bind):
    # A rename keeps every row, and the foreign keys follow the renamed
    # tables, so the archive holds together as it was.
    suffix = archive_suffix(set(sa.inspect(bind).get_table_names()))
    for table in TABLES:
        op.rename_table(table, f"{table}{suffix}")


def _create_legal_page():
    op.create_table(
        "legal_page",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("published", sa.Boolean(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_legal_page_slug"), "legal_page", ["slug"], unique=True)


def _drop_legal_page():
    op.drop_index(op.f("ix_legal_page_slug"), table_name="legal_page")
    op.drop_table("legal_page")


def kind_for(slug):
    """The kind of document a legal_page slug stands for."""
    return KIND_BY_SLUG.get(slug, "other")


def free_slug(slug):
    """``slug``, or ``slug-page`` when it is one of legal's own paths."""
    return f"{slug}-page" if slug in RESERVED_SLUGS else slug


def upgrade():
    _create_tables()
    bind = op.get_bind()
    now = _now()
    locale = _default_locale()
    pages = bind.execute(
        sa.text(
            "SELECT id, slug, title, content, updated_at, published "
            "FROM legal_page ORDER BY id"
        )
    ).mappings()
    for page in list(pages):
        when = page["updated_at"] or now
        published = bool(page["published"])
        document_id = bind.execute(
            sa.text(
                "INSERT INTO legal_document "
                "(slug, kind, title, acceptance_required, created_at) "
                "VALUES (:slug, :kind, :title, :required, :created_at)"
            ),
            {
                "slug": free_slug(page["slug"]),
                "kind": kind_for(page["slug"]),
                "title": page["title"],
                "required": False,
                "created_at": when,
            },
        ).lastrowid
        version_id = bind.execute(
            sa.text(
                "INSERT INTO legal_document_version "
                "(document_id, number, change_summary, effective_at, "
                "requires_reacceptance, created_at, published_at, published_by_id) "
                "VALUES (:document_id, :number, '', :effective_at, :reaccept, "
                ":created_at, :published_at, NULL)"
            ),
            {
                "document_id": document_id,
                "number": 1 if published else None,
                "effective_at": when if published else None,
                "reaccept": False,
                "created_at": when,
                "published_at": when if published else None,
            },
        ).lastrowid
        bind.execute(
            sa.text(
                "INSERT INTO legal_document_text (version_id, locale, title, content) "
                "VALUES (:version_id, :locale, :title, :content)"
            ),
            {
                "version_id": version_id,
                "locale": locale,
                "title": page["title"],
                "content": page["content"] or "",
            },
        )
    _drop_legal_page()


def _text_of(bind, version_id, locale):
    """(title, content) of a version, in ``locale`` when it has it."""
    rows = bind.execute(
        sa.text(
            "SELECT locale, title, content FROM legal_document_text "
            "WHERE version_id = :version_id ORDER BY locale"
        ),
        {"version_id": version_id},
    ).mappings()
    rows = list(rows)
    for row in rows:
        if row["locale"] == locale:
            return row["title"], row["content"]
    return (rows[0]["title"], rows[0]["content"]) if rows else (None, "")


def downgrade():
    _create_legal_page()
    bind = op.get_bind()
    now = _now()
    locale = _default_locale()
    documents = bind.execute(
        sa.text("SELECT id, slug, title, created_at FROM legal_document ORDER BY id")
    ).mappings()
    for document in list(documents):
        in_force = (
            bind.execute(
                sa.text(
                    "SELECT id, effective_at FROM legal_document_version "
                    "WHERE document_id = :id AND published_at IS NOT NULL "
                    "AND effective_at <= :now ORDER BY number DESC LIMIT 1"
                ),
                {"id": document["id"], "now": now},
            )
            .mappings()
            .first()
        )
        draft = (
            bind.execute(
                sa.text(
                    "SELECT id, created_at FROM legal_document_version "
                    "WHERE document_id = :id AND published_at IS NULL "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"id": document["id"]},
            )
            .mappings()
            .first()
        )
        if in_force is not None:
            _title, content = _text_of(bind, in_force["id"], locale)
            updated_at = in_force["effective_at"]
        elif draft is not None:
            _title, content = _text_of(bind, draft["id"], locale)
            updated_at = draft["created_at"]
        else:
            content, updated_at = "", document["created_at"]
        bind.execute(
            sa.text(
                "INSERT INTO legal_page (slug, title, content, updated_at, published) "
                "VALUES (:slug, :title, :content, :updated_at, :published)"
            ),
            {
                "slug": document["slug"],
                "title": document["title"],
                "content": content,
                "updated_at": updated_at,
                "published": in_force is not None,
            },
        )
    if bind.execute(sa.text("SELECT COUNT(*) FROM legal_document_version")).scalar():
        _archive_tables(bind)
    else:
        _drop_tables()
