"""What the legal pages, the panel and the other features ask of legal.

Reading: the version of each document in force, its text in the reader's
language, its history. The panel: documents, drafts, publishing.
Acceptance: what an account has to accept, recording that it did, and the
token a form carries so that what was accepted is what was shown. The
registries of third parties and cookies (registry.py), as they read now,
and as each version was published with them.

Another feature reaches it through the service locator, without importing
legal. A page that opens accounts outside signup's form (an identity
provider's "complete your sign-up" step) asks for the acceptance this way::

    from flask import current_app
    from splent_framework.services.service_locator import get_all_services

    def _legal():
        service = get_all_services(current_app).get("LegalService")
        return service() if service else None

    # Drawing the page: the box, or nothing when there is nothing to accept.
    legal = _legal()
    box = legal.acceptance_box() if legal else ""

    # On the post, before the account is created:
    posted = request.form.get("legal_acceptance")
    error = legal.acceptance_error(posted) if legal else None
    if error:
        ...  # draw the page again with the error; no account yet
    user = create_the_account()
    if legal:
        legal.accept_token(user.id, posted, "orcid")
"""

from datetime import date, datetime, time

from flask import current_app, has_app_context, render_template
from flask_babel import force_locale, format_date
from flask_babel import gettext as _
from markupsafe import Markup

from splent_framework.db import db
from splent_framework.services.BaseService import BaseService
from splent_framework.utils.text import slugify
from splent_io.splent_feature_legal import registry
from splent_io.splent_feature_legal.models import (
    KINDS,
    LegalAcceptance,
    LegalDocument,
    LegalDocumentText,
    LegalDocumentVersion,
    utcnow,
)
from splent_io.splent_feature_legal.repositories import LegalRepository

#: Slugs a document cannot take: the paths of legal's own pages.
RESERVED_SLUGS = frozenset({"accept", "accepted"})

#: The longest channel name an acceptance stores.
CHANNEL_MAX_LENGTH = 32

#: The name the acceptance box posts under, on signup's form and on any
#: other page that draws it.
ACCEPTANCE_FIELD = "legal_acceptance"

#: The list a document of each kind shows under its text, from what the
#: features declare (registry.py).
LISTED_BY_KIND = {"privacy": "third_parties", "cookies": "cookies"}

# What a page shows of each declared entry, and so what a version keeps:
# not who declared it, nor the hosts, which no page shows.
_SHOWN_FIELDS = {
    "third_parties": (
        "key",
        "name",
        "purpose",
        "data",
        "country",
        "legal_basis",
        "privacy_url",
    ),
    "cookies": ("name", "category", "purpose", "duration", "provider"),
}


class LegalError(ValueError):
    """A change the panel or a seeder asked for that legal refuses. The
    message says why, to the person who asked."""


def default_locale() -> str:
    if has_app_context():
        return current_app.config.get("BABEL_DEFAULT_LOCALE", "en") or "en"
    return "en"


def supported_locales() -> list[str]:
    """The product's languages, its default first."""
    default = default_locale()
    supported = ["en"]
    if has_app_context():
        supported = list(current_app.config.get("BABEL_SUPPORTED_LOCALES") or [])
    return [default] + [code for code in supported if code != default]


def reading_locale() -> str:
    """The language the current request reads in."""
    try:
        from splent_framework.managers.locale_manager import current_locale

        return current_locale()
    except Exception:
        return default_locale()


def declared(name: str) -> list[dict]:
    """A list the features declare, as a page shows it in the language in
    force: ``third_parties`` or ``cookies``."""
    entries = (
        registry.third_parties() if name == "third_parties" else registry.cookies()
    )
    fields = _SHOWN_FIELDS[name]
    return [{field: entry[field] for field in fields} for entry in entries]


def declared_lists(kind: str) -> dict | None:
    """The lists a version of a ``kind`` document is published with: the
    third parties for a privacy notice, the cookies for a cookie policy, as
    they read in each language of the product. None for a kind that lists
    nothing."""
    name = LISTED_BY_KIND.get(kind)
    if name is None:
        return None
    by_locale = {}
    for locale in supported_locales():
        with force_locale(locale):
            by_locale[locale] = declared(name)
    return {name: by_locale}


def _in_locale(by_locale: dict, locale: str | None):
    """The value for ``locale``, else for the product's default, else any."""
    for code in (locale, default_locale()):
        if code and code in by_locale:
            return by_locale[code]
    return next(iter(by_locale.values()), [])


def effective_from(day: date | None, now: datetime | None = None) -> datetime:
    """When a version planned for ``day`` comes into force if published at
    ``now``: the start of that day (UTC), and never before ``now``, since a
    text cannot have been in force before anyone could read it."""
    now = now or utcnow()
    if day is None:
        return now
    start = datetime.combine(day, time.min)
    return max(start, now)


class LegalService(BaseService):
    def __init__(self):
        super().__init__(LegalRepository())

    # ── Reading ──────────────────────────────────────────────────────────

    def version_in_force(
        self, document: LegalDocument, at: datetime | None = None
    ) -> LegalDocumentVersion | None:
        at = at or utcnow()
        candidates = [v for v in document.versions if v.in_force(at)]
        return max(candidates, key=lambda v: v.number) if candidates else None

    def scheduled_version(
        self, document: LegalDocument, at: datetime | None = None
    ) -> LegalDocumentVersion | None:
        """The next published version to come into force after ``at``."""
        at = at or utcnow()
        skipped = self.never_in_force(document)
        later = [
            v
            for v in document.versions
            if not v.is_draft and v.effective_at > at and v.id not in skipped
        ]
        return min(later, key=lambda v: v.effective_at) if later else None

    def never_in_force(self, document: LegalDocument) -> set[int]:
        """The ids of the published versions a later one replaced before
        their day came.

        A scheduled version is final like any other, so correcting it is a
        new version for the same day, which takes its place: the earlier
        one is never in force.
        """
        published = [v for v in document.versions if not v.is_draft]
        return {
            v.id
            for v in published
            if any(
                w.number > v.number
                and w.effective_at <= v.effective_at
                and w.published_at < v.effective_at
                for w in published
            )
        }

    def list_published(self) -> list[LegalDocument]:
        """The documents with a version in force, in footer order: by kind
        (privacy, terms, cookies, imprint, other), then by title."""
        documents = [v.document for v in self.repository.versions_in_force(utcnow())]
        order = {kind: i for i, kind in enumerate(KINDS)}
        return sorted(
            documents,
            key=lambda d: (order.get(d.kind, len(KINDS)), d.title.lower(), d.id),
        )

    def get_by_slug(self, slug: str) -> LegalDocument | None:
        return self.repository.get_by_slug(slug)

    def get_published_by_slug(self, slug: str) -> LegalDocument | None:
        """The document, when it has a version in force."""
        document = self.repository.get_by_slug(slug)
        if document is None or self.version_in_force(document) is None:
            return None
        return document

    def history(self, document: LegalDocument) -> list[LegalDocumentVersion]:
        """Every published version, scheduled ones included, newest first."""
        return self.repository.published_versions(document.id)

    def published_version(
        self, document: LegalDocument, number: int
    ) -> LegalDocumentVersion | None:
        return self.repository.published_version(document.id, number)

    def text_for(self, version: LegalDocumentVersion | None, locale: str | None = None):
        """The version's text in the reader's language, else in the
        product's default, else in any it has."""
        if version is None:
            return None
        return version.text(locale or reading_locale(), default_locale())

    def title_for(self, document: LegalDocument, version=None) -> str:
        text = self.text_for(version or self.version_in_force(document))
        return text.title if text and text.title else document.title

    def footer_links(self) -> list[dict]:
        """{slug, title} of every document in force, in footer order."""
        return [
            {"slug": document.slug, "title": self.title_for(document)}
            for document in self.list_published()
        ]

    # ── The panel: documents ─────────────────────────────────────────────

    def all_documents(self) -> list[LegalDocument]:
        return self.repository.all_documents()

    def unique_slug(self, value: str, exclude_id: int | None = None) -> str:
        base = slugify(value) or "page"
        if base in RESERVED_SLUGS:
            base = f"{base}-page"
        slug, i = base, 2
        while self.repository.slug_taken(slug, exclude_id):
            slug, i = f"{base}-{i}", i + 1
        return slug

    def _document_fields(self, title, slug, kind, acceptance_required, exclude_id=None):
        title = (title or "").strip()
        if not title:
            raise LegalError(_("Title is required."))
        kind = (kind or "other").strip()
        if kind not in KINDS:
            raise LegalError(
                _("The kind must be one of %(kinds)s.", kinds=", ".join(KINDS))
            )
        return {
            "title": title,
            "slug": self.unique_slug((slug or "").strip() or title, exclude_id),
            "kind": kind,
            "acceptance_required": bool(acceptance_required),
        }

    def create_document(
        self, title, slug="", kind="other", acceptance_required=False
    ) -> LegalDocument:
        document = LegalDocument(
            **self._document_fields(title, slug, kind, acceptance_required)
        )
        db.session.add(document)
        db.session.commit()
        return document

    def update_document(
        self, document, title, slug="", kind="other", acceptance_required=False
    ) -> LegalDocument:
        fields = self._document_fields(
            title, slug, kind, acceptance_required, exclude_id=document.id
        )
        for key, value in fields.items():
            setattr(document, key, value)
        db.session.commit()
        return document

    def delete_document(self, document: LegalDocument) -> None:
        """Delete a document that never published a version.

        One that did is the record of what the site said, and stays.
        """
        if any(not v.is_draft for v in document.versions):
            raise LegalError(
                _(
                    "%(title)s has published versions, which are kept. "
                    "It can no longer be deleted.",
                    title=document.title,
                )
            )
        db.session.delete(document)
        db.session.commit()

    # ── The panel: versions ──────────────────────────────────────────────

    def save_draft(
        self,
        document: LegalDocument,
        texts: dict,
        change_summary: str = "",
        effective_on: date | None = None,
        requires_reacceptance: bool = False,
        draft: LegalDocumentVersion | None = None,
        require_default_locale: bool = True,
    ) -> LegalDocumentVersion:
        """Create a draft of ``document``, or replace what ``draft`` says.

        ``texts`` maps a locale to ``(title, content)``. A locale with no
        content is left out, and the product's default language needs one
        unless ``require_default_locale`` is false (a seeder that ships its
        text in one language, which then serves every language).
        """
        if draft is not None and not draft.is_draft:
            raise LegalError(
                _("That version is published and cannot change. Start a new version.")
            )
        kept = {}
        for locale, (title, content) in texts.items():
            content = (content or "").strip()
            if content:
                kept[locale] = ((title or "").strip() or document.title, content)
        if not kept:
            raise LegalError(_("A version needs a text in at least one language."))
        if require_default_locale and default_locale() not in kept:
            raise LegalError(
                _(
                    "The text in the default language (%(locale)s) is required.",
                    locale=default_locale(),
                )
            )
        if draft is None:
            draft = LegalDocumentVersion(document=document)
            db.session.add(draft)
        draft.change_summary = (change_summary or "").strip()
        draft.effective_at = (
            datetime.combine(effective_on, time.min) if effective_on else None
        )
        draft.requires_reacceptance = bool(requires_reacceptance)
        existing = {text.locale: text for text in draft.texts}
        for locale, text in list(existing.items()):
            if locale not in kept:
                draft.texts.remove(text)
        for locale, (title, content) in kept.items():
            text = existing.get(locale)
            if text is None:
                draft.texts.append(
                    LegalDocumentText(locale=locale, title=title, content=content)
                )
            else:
                text.title, text.content = title, content
        db.session.commit()
        return draft

    def delete_draft(self, draft: LegalDocumentVersion) -> None:
        if not draft.is_draft:
            raise LegalError(_("A published version is never deleted."))
        db.session.delete(draft)
        db.session.commit()

    def publish(
        self, draft: LegalDocumentVersion, user_id: int | None = None
    ) -> LegalDocumentVersion:
        """Make a draft the next version of its document.

        It gets the next number and comes into force on the day it was
        planned for, or now when that day has passed or none was given.
        From then on it is final. legal-document-published is sent once the
        version is stored.
        """
        if not draft.is_draft:
            raise LegalError(_("That version is already published."))
        if not draft.texts:
            raise LegalError(_("A version without a text cannot be published."))
        now = utcnow()
        planned = draft.effective_at.date() if draft.effective_at else None
        effective_at = effective_from(planned, now)
        # The numbers follow the days the versions come into force: one
        # coming into force before a scheduled one would replace it for good.
        # Scheduled means for a later day, which a database that rounds the
        # seconds of the version in force cannot blur.
        latest = self.repository.latest_to_come_into_force(draft.document_id)
        if (
            latest is not None
            and latest.effective_at.date() > now.date()
            and effective_at < latest.effective_at
        ):
            raise LegalError(
                _(
                    "Version %(number)s comes into force on %(date)s, and a "
                    "later version cannot come into force before it. Plan "
                    "this one for that day, to replace it, or for a later one.",
                    number=latest.number,
                    date=format_date(latest.effective_at, "long"),
                )
            )
        number = self.repository.last_number(draft.document_id) + 1
        # The lists go with the version as the features declare them now,
        # so the version shows them as they were when it was published.
        lists = declared_lists(draft.document.kind)
        # Everything is read first and written in one flush: once the row
        # says published, the models refuse any further change to it.
        with db.session.no_autoflush:
            draft.number = number
            draft.effective_at = effective_at
            draft.published_at = now
            draft.published_by_id = user_id
            draft.lists = lists
        db.session.commit()

        from splent_io.splent_feature_legal.signals import legal_document_published

        legal_document_published.send(
            current_app._get_current_object() if has_app_context() else None,
            document=draft.document,
            version=draft,
            requires_reacceptance=draft.requires_reacceptance,
        )
        return draft

    def lists_of(self, version: LegalDocumentVersion, locale: str | None = None):
        """The lists ``version`` was published with, in the reader's
        language: {"third_parties": [...]} or {"cookies": [...]}, or {} when
        it lists nothing."""
        return {
            name: _in_locale(by_locale, locale or reading_locale())
            for name, by_locale in (version.lists or {}).items()
        }

    def lists_out_of_date(self, document: LegalDocument) -> bool:
        """Whether the features declare something else now than the latest
        published version of ``document`` lists (a service or a cookie
        added, removed or described otherwise). A new version brings the
        list up to date."""
        name = LISTED_BY_KIND.get(document.kind)
        published = [v for v in document.versions if not v.is_draft]
        if name is None or not published:
            return False
        latest = max(published, key=lambda v: v.number)
        kept = _in_locale(((latest.lists or {}).get(name) or {}), default_locale())
        with force_locale(default_locale()):
            return (kept or []) != declared(name)

    def acceptance_counts(self, document: LegalDocument) -> dict[int, int]:
        return self.repository.acceptance_counts(document.id)

    def get_version(self, version_id: int) -> LegalDocumentVersion | None:
        return self.repository.get_version(version_id)

    # ── Acceptance ───────────────────────────────────────────────────────

    def documents_to_accept(
        self, at: datetime | None = None
    ) -> list[LegalDocumentVersion]:
        """The version in force of every document whose acceptance is
        required: what a new account accepts."""
        versions = self.repository.versions_in_force(
            at or utcnow(), acceptance_required=True
        )
        order = {kind: i for i, kind in enumerate(KINDS)}
        return sorted(
            versions,
            key=lambda v: (order.get(v.document.kind, len(KINDS)), v.document_id),
        )

    @staticmethod
    def acceptance_token(versions) -> str:
        """What a form carries to say which versions it showed: their ids."""
        return ",".join(str(v.id) for v in sorted(versions, key=lambda v: v.id))

    def current_token(self) -> str:
        return self.acceptance_token(self.documents_to_accept())

    def pending_for(self, user_id: int) -> list[LegalDocumentVersion]:
        """The versions ``user_id`` has to accept before going on.

        A document whose acceptance is required is pending when the account
        never accepted a version of it, or when a version published after
        the last one it accepted, up to the one in force, asks for
        acceptance again.
        """
        to_accept = self.documents_to_accept()
        if not to_accept:
            return []
        accepted = self.repository.last_accepted_numbers(user_id)
        pending = []
        for version in to_accept:
            last = accepted.get(version.document_id)
            if last is None:
                pending.append(version)
            elif last < version.number and self.repository.reacceptance_between(
                version.document_id, last, version.number
            ):
                pending.append(version)
        return pending

    def record_acceptance(
        self, user_id: int, versions, channel: str
    ) -> list[LegalAcceptance]:
        """Record that ``user_id`` accepted ``versions`` (ids or versions).

        Only versions in force count. One the account already accepted is
        not recorded twice. ``channel`` says how it was given: signup,
        reaccept, or the name of the feature that asked (orcid, github...).
        """
        channel = (channel or "").strip()
        if not channel or len(channel) > CHANNEL_MAX_LENGTH:
            raise LegalError(
                f"An acceptance needs a channel of 1 to {CHANNEL_MAX_LENGTH} characters."
            )
        now = utcnow()
        already = self.repository.accepted_version_ids(user_id)
        recorded = []
        for item in versions:
            version = (
                item
                if isinstance(item, LegalDocumentVersion)
                else self.repository.get_version(int(item))
            )
            if version is None or not version.in_force(now) or version.id in already:
                continue
            acceptance = LegalAcceptance(
                user_id=user_id, version_id=version.id, accepted_at=now, channel=channel
            )
            db.session.add(acceptance)
            already.add(version.id)
            recorded.append(acceptance)
        if recorded:
            db.session.commit()
        return recorded

    def accept_token(self, user_id: int, token: str, channel: str) -> bool:
        """Record the acceptance a form posted, when ``token`` names exactly
        the versions to accept now. False when they changed meanwhile, or
        when the form named none."""
        versions = self.documents_to_accept()
        if not versions or not token or token != self.acceptance_token(versions):
            return False
        self.record_acceptance(user_id, versions, channel)
        return True

    def acceptance_error(self, posted: str | None, token: str | None = None):
        """Why a posted acceptance box does not count, or None when it does
        or when there was nothing to accept.

        ``token`` is what the box was drawn with, by default the versions to
        accept now (current_token).
        """
        token = self.current_token() if token is None else token
        if not token:
            return None
        if not posted:
            return _("Tick the box to accept the legal texts.")
        if posted != token:
            return _(
                "The legal texts changed while you were reading them. "
                "Read them again and tick the box."
            )
        return None

    def acceptance_box(self, name: str = ACCEPTANCE_FIELD, error: str | None = None):
        """The acceptance box as HTML, for a form that is not signup's.

        The same checkbox and sentence signup's form draws, posting the
        token under ``name``, and ``error`` under it when given. Empty when
        there is nothing to accept.
        """
        from splent_io.splent_feature_legal.forms import acceptance_sentence

        versions = self.documents_to_accept()
        if not versions:
            return Markup("")
        return Markup(
            render_template(
                "legal/_acceptance_box.html",
                name=name,
                token=self.acceptance_token(versions),
                sentence=acceptance_sentence(versions),
                error=error,
            )
        )

    def ids_in_token(self, token: str) -> list[int]:
        ids = []
        for part in (token or "").split(","):
            part = part.strip()
            if part.isdigit():
                ids.append(int(part))
        return ids

    def acceptances_of(self, user_id: int) -> list[LegalAcceptance]:
        return self.repository.acceptances_of(user_id)

    # ── Third parties and cookies ────────────────────────────────────────

    def third_parties(self) -> list[dict]:
        return registry.third_parties()

    def cookies(self) -> list[dict]:
        return registry.cookies()

    def third_party_hosts(self) -> list[str]:
        """The hosts the declared third parties are reached at, for a
        content security policy or a test of the hosts a page contacts."""
        return registry.third_party_hosts()
