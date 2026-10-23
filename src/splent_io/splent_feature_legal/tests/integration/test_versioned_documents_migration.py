"""legal0002 against the test database, up and down.

Each test rebuilds legal_page as the first revision left it, fills it, and
runs the migration's upgrade and downgrade on it the way Alembic does. The
tables go back to what the models say when the test ends.
"""

import importlib.util
from datetime import datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from splent_framework.db import db
from splent_framework.fixtures.fixtures import _reset_db

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
VERSIONS = MIGRATIONS / "versions"
UPDATED = datetime(2025, 3, 1, 9, 30, 0)
NEW_TABLES = (
    "legal_acceptance",
    "legal_document_text",
    "legal_document_version",
    "legal_document",
)


def _load(filename):
    spec = importlib.util.spec_from_file_location(
        f"{filename[:-3]}_under_test", VERSIONS / filename
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FIRST = _load("eb7ad7d27094_splent_feature_legal.py")
MIGRATION = _load("legal0002_versioned_documents.py")


def _run(module, step):
    # The ORM session lets go of the tables first, or MariaDB makes the DDL
    # wait for it.
    db.session.remove()
    with db.engine.connect() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()
        connection.commit()


def _rows(sql, **params):
    with db.engine.connect() as connection:
        return [dict(row._mapping) for row in connection.execute(sa.text(sql), params)]


def _insert_page(slug, title, content, published, updated_at=UPDATED):
    with db.engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO legal_page (slug, title, content, updated_at, published) "
                "VALUES (:slug, :title, :content, :updated_at, :published)"
            ),
            {
                "slug": slug,
                "title": title,
                "content": content,
                "updated_at": updated_at,
                "published": published,
            },
        )


def _tables():
    return set(sa.inspect(db.engine).get_table_names())


def _drop_archives():
    archives = [t for t in _tables() if t.startswith("legal_") and "_archive" in t]
    with db.engine.begin() as connection:
        connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=0"))
        for table in archives:
            connection.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
        connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=1"))


@pytest.fixture
def legacy_table(test_app):
    """legal_page as revision eb7ad7d27094 created it, and none of the
    tables that replace it."""
    with test_app.app_context():
        _reset_db()
        db.session.remove()
        with db.engine.begin() as connection:
            # legal_page too: the models no longer know it, so a run that
            # stopped halfway could leave it behind.
            for table in (*NEW_TABLES, "legal_page"):
                connection.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
        _drop_archives()
        _run(FIRST, "upgrade")
        yield test_app
        db.session.remove()
        with db.engine.begin() as connection:
            connection.execute(sa.text("DROP TABLE IF EXISTS legal_page"))
        _drop_archives()
        _reset_db()


def test_each_page_becomes_a_document_with_its_text(legacy_table):
    locale = legacy_table.config.get("BABEL_DEFAULT_LOCALE") or "en"
    _insert_page("privacy-policy", "Privacy Policy", "<p>What we keep.</p>", True)
    _insert_page("terms", "Terms", "<p>Not yet.</p>", False)
    _insert_page("accept", "Accept", "<p>A page in the way.</p>", True)
    _insert_page("politica-de-cookies", "Cookies", "<p>Técnicas.</p>", True)

    _run(MIGRATION, "upgrade")

    assert "legal_page" not in _tables()
    documents = _rows(
        "SELECT slug, kind, title, acceptance_required FROM legal_document ORDER BY id"
    )
    assert documents == [
        {
            "slug": "privacy-policy",
            "kind": "privacy",
            "title": "Privacy Policy",
            "acceptance_required": 0,
        },
        {"slug": "terms", "kind": "terms", "title": "Terms", "acceptance_required": 0},
        {
            "slug": "accept-page",
            "kind": "other",
            "title": "Accept",
            "acceptance_required": 0,
        },
        {
            "slug": "politica-de-cookies",
            "kind": "cookies",
            "title": "Cookies",
            "acceptance_required": 0,
        },
    ]
    versions = _rows(
        "SELECT v.number, v.effective_at, v.published_at, v.lists, t.locale, "
        "t.title, t.content FROM legal_document_version v "
        "JOIN legal_document_text t ON t.version_id = v.id ORDER BY v.document_id"
    )
    # A published page is version 1, in force since it was last updated, and
    # lists nothing, as it did.
    assert versions[0] == {
        "number": 1,
        "effective_at": UPDATED,
        "published_at": UPDATED,
        "lists": None,
        "locale": locale,
        "title": "Privacy Policy",
        "content": "<p>What we keep.</p>",
    }
    # An unpublished one is a draft.
    assert versions[1]["number"] is None
    assert versions[1]["published_at"] is None
    assert versions[1]["content"] == "<p>Not yet.</p>"


def test_the_downgrade_puts_the_text_in_force_back(legacy_table):
    _insert_page("privacy-policy", "Privacy Policy", "<p>Version one.</p>", True)
    _insert_page("terms", "Terms", "<p>A draft.</p>", False)
    _run(MIGRATION, "upgrade")

    # A second version in force, the way the panel publishes it.
    with db.engine.begin() as connection:
        document_id = connection.execute(
            sa.text("SELECT id FROM legal_document WHERE slug = 'privacy-policy'")
        ).scalar()
        version_id = connection.execute(
            sa.text(
                "INSERT INTO legal_document_version (document_id, number, "
                "change_summary, effective_at, requires_reacceptance, created_at, "
                "published_at) VALUES (:id, 2, '', :when, 0, :when, :when)"
            ),
            {"id": document_id, "when": datetime(2026, 1, 1)},
        ).lastrowid
        connection.execute(
            sa.text(
                "INSERT INTO legal_document_text (version_id, locale, title, content) "
                "VALUES (:id, 'en', 'Privacy Policy', '<p>Version two.</p>')"
            ),
            {"id": version_id},
        )

        connection.execute(
            sa.text(
                "INSERT INTO legal_acceptance (user_id, version_id, accepted_at, "
                "channel) VALUES (7, :id, :when, 'signup')"
            ),
            {"id": version_id, "when": datetime(2026, 1, 2)},
        )

    _run(MIGRATION, "downgrade")

    assert not _tables() & set(NEW_TABLES)
    pages = _rows(
        "SELECT slug, title, content, updated_at, published FROM legal_page ORDER BY id"
    )
    assert pages == [
        {
            "slug": "privacy-policy",
            "title": "Privacy Policy",
            "content": "<p>Version two.</p>",
            "updated_at": datetime(2026, 1, 1),
            "published": 1,
        },
        {
            "slug": "terms",
            "title": "Terms",
            "content": "<p>A draft.</p>",
            "updated_at": UPDATED,
            "published": 0,
        },
    ]
    # What legal_page cannot hold is kept, not deleted: the history and the
    # acceptances, in the archive.
    assert {f"{table}_archive" for table in NEW_TABLES} <= _tables()
    assert _rows(
        "SELECT number FROM legal_document_version_archive "
        "WHERE published_at IS NOT NULL ORDER BY number"
    ) == [{"number": 1}, {"number": 2}]
    assert _rows("SELECT user_id, channel FROM legal_acceptance_archive") == [
        {"user_id": 7, "channel": "signup"}
    ]


def test_upgrading_and_downgrading_again_keeps_each_archive(legacy_table):
    _insert_page("privacy-policy", "Privacy Policy", "<p>One.</p>", True)
    _run(MIGRATION, "upgrade")
    _run(MIGRATION, "downgrade")
    _run(MIGRATION, "upgrade")
    _run(MIGRATION, "downgrade")

    assert {f"{table}_archive" for table in NEW_TABLES} <= _tables()
    assert {f"{table}_archive_2" for table in NEW_TABLES} <= _tables()
    assert _rows("SELECT slug, content FROM legal_page") == [
        {"slug": "privacy-policy", "content": "<p>One.</p>"}
    ]


def test_a_database_without_versions_keeps_no_archive(legacy_table):
    _run(MIGRATION, "upgrade")
    _run(MIGRATION, "downgrade")
    assert "legal_page" in _tables()
    assert not [t for t in _tables() if "_archive" in t]


def test_the_archive_takes_the_first_free_name():
    assert MIGRATION.archive_suffix(set()) == "_archive"
    taken = {"legal_document_archive", "legal_acceptance_archive_2"}
    assert MIGRATION.archive_suffix(taken) == "_archive_3"


def _table_of(difference):
    """The table an autogenerate difference is about."""
    if isinstance(difference, list):  # the modify_* ones come grouped
        return difference[0][2]
    kind, subject = difference[0], difference[1]
    if kind in ("add_table", "remove_table"):
        return subject.name
    if kind in ("add_column", "remove_column"):
        return difference[2]
    return getattr(getattr(subject, "table", None), "name", "")


def test_the_upgrade_builds_what_the_models_describe(legacy_table):
    _run(MIGRATION, "upgrade")
    with db.engine.connect() as connection:
        differences = compare_metadata(
            MigrationContext.configure(connection), db.metadata
        )
    assert [d for d in differences if _table_of(d).startswith("legal_")] == []


def test_the_revisions_form_one_line():
    script = ScriptDirectory(str(MIGRATIONS))
    assert script.get_heads() == [MIGRATION.revision]
    assert script.get_revision(MIGRATION.revision).down_revision == FIRST.revision
