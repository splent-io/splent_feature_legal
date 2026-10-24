"""
Integration tests for splent_feature_legal.

Integration tests exercise services and repositories against a real
test database.  They verify that queries, transactions and model
relationships work correctly, without going through HTTP.
"""

from datetime import timedelta

import pytest
import sqlalchemy as sa

from splent_framework.db import db
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_legal.models import (
    LegalAcceptance,
    LegalDocumentText,
    LegalDocumentVersion,
    PublishedVersionIsFinal,
    utcnow,
)
from splent_io.splent_feature_legal.services import (
    LegalError,
    LegalService,
    supported_locales,
)
from splent_io.splent_feature_legal.signals import legal_document_published


def _tomorrow():
    return (utcnow() + timedelta(days=1)).date()


def _account(email="legal-reader@example.com"):
    return UserRepository().create(email=email, password="analytical", active=True)


def test_only_a_version_in_force_publishes_a_document(test_client, make_document):
    with test_client.application.app_context():
        make_document("privacy-policy")
        make_document("terms", title="Terms", kind="terms", published=False)
        make_document(
            "cookies", title="Cookies", kind="cookies", effective_on=_tomorrow()
        )
        service = LegalService()
        assert [d.slug for d in service.list_published()] == ["privacy-policy"]
        assert service.get_published_by_slug("terms") is None
        assert service.get_published_by_slug("cookies") is None
        assert service.get_by_slug("terms") is not None


def test_the_footer_lists_the_documents_by_kind(test_client, make_document):
    with test_client.application.app_context():
        make_document("about-data", title="About data", kind="other")
        make_document("cookie-policy", title="Cookies", kind="cookies")
        make_document("terms", title="Terms", kind="terms")
        make_document("privacy-policy", title="Privacy", kind="privacy")
        assert [link["slug"] for link in LegalService().footer_links()] == [
            "privacy-policy",
            "terms",
            "cookie-policy",
            "about-data",
        ]


def test_publishing_numbers_the_versions_and_the_last_one_is_in_force(
    test_client, make_document, add_version
):
    with test_client.application.app_context():
        document_id, first_id = make_document()
        second_id = add_version(document_id)
        service = LegalService()
        document = service.get_by_id(document_id)
        assert [v.number for v in service.history(document)] == [2, 1]
        assert service.version_in_force(document).id == second_id
        assert service.published_version(document, 1).id == first_id


def test_a_scheduled_version_waits_for_its_day(test_client, make_document, add_version):
    with test_client.application.app_context():
        document_id, first_id = make_document()
        later_id = add_version(document_id, effective_on=_tomorrow())
        service = LegalService()
        document = service.get_by_id(document_id)
        assert service.version_in_force(document).id == first_id
        assert service.scheduled_version(document).id == later_id
        day_after = utcnow() + timedelta(days=2)
        assert service.version_in_force(document, day_after).id == later_id


def test_a_published_version_and_its_texts_never_change(test_client, make_document):
    with test_client.application.app_context():
        _document_id, version_id = make_document()
        service = LegalService()
        version = service.get_version(version_id)

        version.change_summary = "Quietly rewritten"
        with pytest.raises(PublishedVersionIsFinal):
            db.session.flush()
        db.session.rollback()

        version = service.get_version(version_id)
        version.texts[0].content = "<p>Something else.</p>"
        with pytest.raises(PublishedVersionIsFinal):
            db.session.flush()
        db.session.rollback()

        version = service.get_version(version_id)
        version.texts.append(
            LegalDocumentText(locale="fr", title="Vie privée", content="<p>Non.</p>")
        )
        with pytest.raises(PublishedVersionIsFinal):
            db.session.flush()
        db.session.rollback()

        version = service.get_version(version_id)
        db.session.delete(version)
        with pytest.raises(PublishedVersionIsFinal):
            db.session.flush()
        db.session.rollback()

        version = service.get_version(version_id)
        assert version.texts[0].content == "<p>What we keep.</p>"
        assert version.change_summary == ""


def test_a_published_version_is_final_whatever_the_session_remembers(
    test_client, make_document
):
    """The check reads what the database holds: a text added by its
    version_id alone, attributes a commit expired, a text moved from a draft
    and a bulk statement are refused like the rest."""
    with test_client.application.app_context():
        document_id, version_id = make_document()
        service = LegalService()
        text_id = service.get_version(version_id).texts[0].id

        db.session.add(
            LegalDocumentText(
                version_id=version_id, locale="es", title="T", content="<p>No.</p>"
            )
        )
        with pytest.raises(PublishedVersionIsFinal):
            db.session.flush()
        db.session.rollback()

        version = service.get_version(version_id)
        db.session.commit()  # every attribute expired
        version.published_at = None
        version.number = None
        with pytest.raises(PublishedVersionIsFinal):
            db.session.commit()
        db.session.rollback()

        text = db.session.get(LegalDocumentText, text_id)
        db.session.commit()
        text.content = "<p>Rewritten.</p>"
        with pytest.raises(PublishedVersionIsFinal):
            db.session.commit()
        db.session.rollback()

        draft = service.save_draft(
            service.get_by_id(document_id), {"en": ("T", "<p>A draft.</p>")}
        )
        moved = draft.texts[0]
        db.session.commit()
        moved.version_id = version_id
        with pytest.raises(PublishedVersionIsFinal):
            db.session.commit()
        db.session.rollback()

        with pytest.raises(PublishedVersionIsFinal):
            LegalDocumentText.query.filter_by(version_id=version_id).update(
                {"content": "<p>Bulk.</p>"}
            )
        db.session.rollback()
        with pytest.raises(PublishedVersionIsFinal):
            db.session.execute(
                sa.delete(LegalDocumentVersion).where(
                    LegalDocumentVersion.id == version_id
                )
            )
        db.session.rollback()

        version = service.get_version(version_id)
        assert version.number == 1
        assert [(t.locale, t.content) for t in version.texts] == [
            ("en", "<p>What we keep.</p>")
        ]


def test_a_draft_still_changes_after_a_commit(test_client, make_document):
    with test_client.application.app_context():
        _document_id, draft_id = make_document(published=False)
        service = LegalService()
        draft = service.get_version(draft_id)
        db.session.commit()
        draft.texts[0].content = "<p>Second thoughts.</p>"
        draft.change_summary = "Reworded"
        db.session.commit()
        assert (
            service.get_version(draft_id).texts[0].content == "<p>Second thoughts.</p>"
        )


def test_a_later_version_never_comes_into_force_before_a_scheduled_one(
    test_client, make_document, add_version
):
    """A version that came into force before a scheduled one would replace
    it for good. It has to be planned for that day, where it takes the
    scheduled one's place, or for a later one."""
    in_ten_days = (utcnow() + timedelta(days=10)).date()
    with test_client.application.app_context():
        document_id, first_id = make_document()
        second_id = add_version(document_id, effective_on=in_ten_days)
        service = LegalService()
        for day in (None, in_ten_days - timedelta(days=5)):
            draft = service.save_draft(
                service.get_by_id(document_id),
                {"en": ("T", "<p>Too early.</p>")},
                effective_on=day,
            )
            with pytest.raises(LegalError, match="Version 2 comes into force on"):
                service.publish(draft)
            db.session.rollback()
            service.delete_draft(service.get_version(draft.id))

        document = service.get_by_id(document_id)
        assert service.version_in_force(document).id == first_id
        assert service.scheduled_version(document).id == second_id
        assert service.never_in_force(document) == set()

        third_id = add_version(document_id, effective_on=in_ten_days)
        document = service.get_by_id(document_id)
        assert service.scheduled_version(document).id == third_id
        assert service.never_in_force(document) == {second_id}
        later = utcnow() + timedelta(days=20)
        assert service.version_in_force(document, later).id == third_id

        fourth_id = add_version(
            document_id, effective_on=in_ten_days + timedelta(days=1)
        )
        document = service.get_by_id(document_id)
        assert service.never_in_force(document) == {second_id}
        assert service.version_in_force(document, later).id == fourth_id


def test_the_lists_are_published_with_the_version(
    test_client, make_document, legal_registry
):
    legal_registry.register_third_party(
        "zenodo", "Zenodo (CERN)", purpose="Deposits.", hosts=["zenodo.org"]
    )
    legal_registry.register_cookie(
        "remember_token", category="necessary", purpose="Remembers.", duration="1 year"
    )
    with test_client.application.app_context():
        _privacy, privacy_v1 = make_document()
        cookies_id, cookies_v1 = make_document(
            "cookie-policy", title="Cookies", kind="cookies"
        )
        _terms, terms_v1 = make_document("terms", title="Terms", kind="terms")
        service = LegalService()
        privacy = service.get_version(privacy_v1).lists["third_parties"]
        assert list(privacy) == supported_locales()
        assert privacy["en"] == [
            {
                "key": "zenodo",
                "name": "Zenodo (CERN)",
                "purpose": "Deposits.",
                "data": [],
                "country": "",
                "legal_basis": "",
                "privacy_url": "",
            }
        ]
        assert service.get_version(cookies_v1).lists["cookies"]["en"] == [
            {
                "name": "remember_token",
                "category": "necessary",
                "purpose": "Remembers.",
                "duration": "1 year",
                "provider": "",
            }
        ]
        assert service.get_version(terms_v1).lists is None
        assert not service.lists_out_of_date(service.get_by_id(cookies_id))
        legal_registry.register_cookie(
            "_pk_id", category="analytics", purpose="Counts.", duration="13 months"
        )
        assert service.lists_out_of_date(service.get_by_id(cookies_id))


def test_the_service_refuses_to_edit_or_delete_what_was_published(
    test_client, make_document
):
    with test_client.application.app_context():
        document_id, version_id = make_document()
        service = LegalService()
        version = service.get_version(version_id)
        with pytest.raises(LegalError):
            service.save_draft(
                version.document, {"en": ("T", "<p>x</p>")}, draft=version
            )
        with pytest.raises(LegalError):
            service.delete_draft(version)
        with pytest.raises(LegalError):
            service.delete_document(service.get_by_id(document_id))


def test_a_draft_changes_and_goes_until_it_is_published(test_client, make_document):
    with test_client.application.app_context():
        document_id, draft_id = make_document(published=False)
        service = LegalService()
        draft = service.get_version(draft_id)
        service.save_draft(
            draft.document,
            {
                "en": ("Privacy", "<p>Better.</p>"),
                "es": ("Privacidad", "<p>Mejor.</p>"),
            },
            draft=draft,
        )
        assert sorted(t.locale for t in service.get_version(draft_id).texts) == [
            "en",
            "es",
        ]
        service.delete_draft(service.get_version(draft_id))
        assert service.get_version(draft_id) is None
        service.delete_document(service.get_by_id(document_id))
        assert service.get_by_id(document_id) is None


def test_the_default_language_needs_a_text(test_client, make_document):
    with test_client.application.app_context():
        document_id, _version_id = make_document()
        service = LegalService()
        document = service.get_by_id(document_id)
        default = test_client.application.config.get("BABEL_DEFAULT_LOCALE", "en")
        other = "xx" if default != "xx" else "yy"
        with pytest.raises(LegalError):
            service.save_draft(document, {other: ("T", "<p>Only elsewhere.</p>")})
        with pytest.raises(LegalError):
            service.save_draft(document, {default: ("T", "   ")})


def test_the_text_follows_the_reader_and_falls_back(test_client, make_document):
    with test_client.application.app_context():
        _document_id, version_id = make_document(
            texts={
                "en": ("Privacy", "<p>English</p>"),
                "es": ("Privacidad", "<p>Español</p>"),
            }
        )
        service = LegalService()
        version = service.get_version(version_id)
        assert service.text_for(version, "es").title == "Privacidad"
        assert (
            service.text_for(version, "de").locale
            == service.text_for(version, None).locale
        )


def test_publishing_announces_the_version(test_client, make_document):
    sent = []

    def listener(sender, **kwargs):
        sent.append(kwargs)

    legal_document_published.connect(listener)
    try:
        with test_client.application.app_context():
            document_id, draft_id = make_document(published=False)
            service = LegalService()
            draft = service.get_version(draft_id)
            draft.requires_reacceptance = True
            db.session.commit()
            service.publish(draft)
    finally:
        legal_document_published.disconnect(listener)
    (message,) = sent
    assert message["version"].number == 1
    assert message["document"].id == document_id
    assert message["requires_reacceptance"] is True


def test_an_acceptance_is_recorded_once_and_only_for_a_version_in_force(
    test_client, make_document
):
    with test_client.application.app_context():
        user = _account()
        _doc, in_force_id = make_document(acceptance_required=True)
        _doc, draft_id = make_document(
            "terms", title="Terms", kind="terms", published=False
        )
        _doc, later_id = make_document(
            "cookies", title="Cookies", kind="cookies", effective_on=_tomorrow()
        )
        service = LegalService()
        recorded = service.record_acceptance(
            user.id, [in_force_id, draft_id, later_id, 999999], "signup"
        )
        assert [a.version_id for a in recorded] == [in_force_id]
        assert service.record_acceptance(user.id, [in_force_id], "signup") == []
        (acceptance,) = service.acceptances_of(user.id)
        assert acceptance.channel == "signup"
        with pytest.raises(LegalError):
            service.record_acceptance(user.id, [in_force_id], "")


def test_accept_token_records_only_what_is_to_be_accepted_now(
    test_client, make_document, add_version
):
    with test_client.application.app_context():
        user = _account()
        document_id, first_id = make_document(acceptance_required=True)
        service = LegalService()
        stale = service.current_token()
        assert stale == str(first_id)
        add_version(document_id)
        assert service.accept_token(user.id, stale, "orcid") is False
        assert service.acceptances_of(user.id) == []
        assert service.accept_token(user.id, service.current_token(), "orcid") is True
        assert [a.channel for a in service.acceptances_of(user.id)] == ["orcid"]


#: An account id no row the reset leaves behind points at. The test
#: database is shared, and a framework before 1.23 resets only the tables
#: of the app under test: in the neutral app of the release gate, which
#: loads no profile, the user_profile row a product run left for user 1
#: survived and named the account this test opens, whose deletion then
#: failed on the foreign key. Ids start at 1 after every reset.
UNREFERENCED_ID = 910_001


def test_an_account_takes_its_acceptances_with_it(test_client, make_document):
    with test_client.application.app_context():
        user = UserRepository().create(
            id=UNREFERENCED_ID,
            email="legal-reader@example.com",
            password="analytical",
            active=True,
        )
        _doc, version_id = make_document(acceptance_required=True)
        LegalService().record_acceptance(user.id, [version_id], "signup")
        user_id = user.id
        db.session.delete(user)
        db.session.commit()
        assert LegalAcceptance.query.filter_by(user_id=user_id).count() == 0


def test_seeding_creates_and_publishes_once(test_client):
    from splent_io.splent_feature_legal.seeding import seed_documents

    documents = [
        {
            "slug": "terms",
            "kind": "terms",
            "title": "Terms of use",
            "acceptance_required": True,
            "versions": [
                {"texts": {"en": ("Terms of use", "<p>One.</p>")}},
                {
                    "texts": {"en": ("Terms of use", "<p>Two.</p>")},
                    "change_summary": "Second",
                    "requires_reacceptance": True,
                },
            ],
        },
        {"title": "Imprint", "kind": "imprint", "versions": []},
    ]
    with test_client.application.app_context():
        created = seed_documents(documents)
        assert [d.slug for d in created] == ["terms", "imprint"]
        assert seed_documents(documents) == []
        service = LegalService()
        terms = service.get_by_slug("terms")
        assert terms.acceptance_required is True
        assert [v.number for v in service.history(terms)] == [2, 1]
        assert service.version_in_force(terms).change_summary == "Second"


def test_a_seeded_version_can_wait_for_review(test_client):
    from splent_io.splent_feature_legal.seeding import seed_documents

    documents = [
        {
            "slug": "privacy",
            "kind": "privacy",
            "title": "Privacy notice",
            "versions": [
                {
                    "texts": {"en": ("Privacy notice", "<p>[[CONTROLLER]]</p>")},
                    "draft": True,
                }
            ],
        }
    ]
    with test_client.application.app_context():
        seed_documents(documents)
        service = LegalService()
        document = service.get_by_slug("privacy")
        assert service.version_in_force(document) is None
        assert [v.is_draft for v in document.versions] == [True]
        assert service.get_published_by_slug("privacy") is None


def test_the_neutral_seed_gives_a_privacy_notice_and_a_cookie_policy(test_client):
    from splent_io.splent_feature_legal.seeders import LegalSeeder

    with test_client.application.app_context():
        LegalSeeder().run()
        service = LegalService()
        assert [(d.slug, d.kind) for d in service.list_published()] == [
            ("privacy-policy", "privacy"),
            ("cookie-policy", "cookies"),
        ]
        assert not any(d.acceptance_required for d in service.all_documents())


def test_a_reserved_path_is_never_a_slug(test_client):
    with test_client.application.app_context():
        service = LegalService()
        assert service.create_document("Accept", slug="accept").slug == "accept-page"
        assert service.create_document("Accepted").slug == "accepted-page"
