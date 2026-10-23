"""Seeding legal documents, for legal's own seeder and for a product's.

legal seeds a neutral privacy notice and cookie policy (seeders.py). A
product with its own wording takes that seeder over and seeds its texts
with :func:`seed_documents`, from src/<product>/seeders.py::

    from splent_framework.seeders.BaseSeeder import BaseSeeder
    from splent_io.splent_feature_legal.seeding import seed_documents

    DOCUMENTS = [
        {
            "slug": "privacy",
            "kind": "privacy",
            "title": "Privacy notice",
            "acceptance_required": True,
            "versions": [
                {
                    "texts": {
                        "en": ("Privacy notice", "<p>...</p>"),
                        "es": ("Aviso de privacidad", "<p>...</p>"),
                    },
                },
            ],
        },
    ]

    class ProductLegalSeeder(BaseSeeder):
        replaces = ("splent_io.splent_feature_legal.seeders",)

        def run(self):
            seed_documents(DOCUMENTS)

Import the function and never a seeder class: db:seed runs every seeder
class it finds in a module, the imported ones too.
"""

from splent_framework.utils.text import slugify
from splent_io.splent_feature_legal.services import LegalService


def seed_documents(documents, published_by_id: int | None = None) -> list:
    """Create each document of ``documents`` and publish its versions.

    Each document is a dict with ``title`` and, optionally, ``slug`` (from
    the title when left out), ``kind`` (one of models.KINDS, ``"other"`` by
    default), ``acceptance_required`` (false by default) and ``versions``.
    Each version is a dict with ``texts`` (a locale to ``(title,
    content)``, content in HTML, cleaned when shown) and, optionally,
    ``change_summary``, ``effective_on`` (a date, never earlier than the
    moment it is seeded), ``requires_reacceptance`` and ``draft``. They are
    published in order, as versions 1, 2..., except a version with
    ``draft=True``, which stays a draft for someone to review and publish
    from the panel (a text the data protection officer has to approve).

    A document whose slug is there already is left as it is, so seeding
    again, or after the panel wrote the document, never touches what was
    published.

    Returns the documents it created.

    Each published version keeps the lists the features declare at that
    moment (the third parties of a privacy notice, the cookies of a cookie
    policy), so seed from a product whose features are all loaded, as
    db:seed does.

    Raises:
        services.LegalError: on a document or a version legal refuses (no
            title, an unknown kind, a version without text, a version
            planned before an earlier one that is scheduled).
    """
    service = LegalService()
    created = []
    for spec in documents:
        slug = (spec.get("slug") or "").strip() or slugify(spec["title"])
        if service.get_by_slug(slug) is not None:
            continue
        document = service.create_document(
            spec["title"],
            slug=slug,
            kind=spec.get("kind", "other"),
            acceptance_required=spec.get("acceptance_required", False),
        )
        for version in spec.get("versions", ()):
            draft = service.save_draft(
                document,
                version["texts"],
                change_summary=version.get("change_summary", ""),
                effective_on=version.get("effective_on"),
                requires_reacceptance=version.get("requires_reacceptance", False),
                require_default_locale=False,
            )
            if not version.get("draft", False):
                service.publish(draft, published_by_id)
        created.append(document)
    return created
