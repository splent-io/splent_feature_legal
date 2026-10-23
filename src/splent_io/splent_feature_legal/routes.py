from datetime import date
from urllib.parse import urlparse

from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_babel import gettext as _
from flask_babel import lazy_gettext as _l
from flask_login import current_user, login_required

from splent_io.splent_feature_legal import legal_bp
from splent_io.splent_feature_legal.forms import AcceptForm
from splent_io.splent_feature_legal.models import KINDS, utcnow
from splent_io.splent_feature_legal.registry import COOKIE_CATEGORIES
from splent_io.splent_feature_legal.services import LegalError, supported_locales
from splent_framework.decorators.decorators import role_required
from splent_framework.services.service_locator import service_proxy

# Only the panel's accounts manage this content, staff included (as in media).
PANEL_ROLES = ("admin", "staff")

legal_service = service_proxy("LegalService")

#: How the pages name each kind of document and each kind of cookie.
KIND_LABELS = {
    "privacy": _l("Privacy notice"),
    "terms": _l("Terms of use"),
    "cookies": _l("Cookie policy"),
    "imprint": _l("Legal notice"),
    "other": _l("Other"),
}
COOKIE_LABELS = {
    "necessary": _l("Strictly necessary"),
    "preferences": _l("Preferences"),
    "analytics": _l("Analytics"),
}


@legal_bp.context_processor
def _labels():
    return {
        "legal_kind_labels": KIND_LABELS,
        "legal_cookie_categories": COOKIE_LABELS,
    }


def _safe_next(value):
    """A path on this site to go back to, or None for anything else."""
    value = (value or "").strip()
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return None
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc:
        return None
    return value


# =====================================================================
# PUBLIC
# =====================================================================
@legal_bp.route("/legal/accept", methods=["GET", "POST"])
@login_required
def accept():
    """What the signed-in account has to accept before going on."""
    form = AcceptForm()
    next_url = _safe_next(form.next.data) or _safe_next(request.args.get("next"))
    form.next.data = next_url or ""
    pending = legal_service.pending_for(current_user.id)
    if not pending:
        return redirect(next_url or url_for("legal.accepted"))
    # The box stands for what this page lists, and that is what is recorded.
    form.legal_acceptance.offer(pending)
    if form.validate_on_submit():
        # reaccept for a document the account had accepted before, prompt
        # for one it accepts here for the first time.
        known = {
            a.version.document_id for a in legal_service.acceptances_of(current_user.id)
        }
        for channel, versions in (
            ("prompt", [v for v in pending if v.document_id not in known]),
            ("reaccept", [v for v in pending if v.document_id in known]),
        ):
            if versions:
                legal_service.record_acceptance(current_user.id, versions, channel)
        flash(_("Thank you. Your acceptance is recorded."), "success")
        return redirect(next_url or url_for("legal.accepted"))
    texts = {v.id: legal_service.text_for(v) for v in pending}
    return render_template("legal/accept.html", form=form, pending=pending, texts=texts)


@legal_bp.route("/legal/accepted", methods=["GET"])
@login_required
def accepted():
    """Which versions the signed-in account accepted, and when."""
    acceptances = legal_service.acceptances_of(current_user.id)
    titles = {
        a.id: legal_service.title_for(a.version.document, a.version)
        for a in acceptances
    }
    return render_template(
        "legal/accepted.html", acceptances=acceptances, titles=titles
    )


def _public_document(slug):
    document = legal_service.get_by_slug(slug)
    if document is None:
        abort(404)
    return document


def _cookie_groups(cookies):
    """The declared cookies as (category, cookies), in category order."""
    return [
        (category, [c for c in cookies if c["category"] == category])
        for category in COOKIE_CATEGORIES
        if any(c["category"] == category for c in cookies)
    ]


def _list_context(version):
    """What the list templates draw for ``version``: the lists it was
    published with, in the reader's language."""
    lists = legal_service.lists_of(version)
    return {
        "third_parties": lists.get("third_parties") or [],
        "cookie_groups": _cookie_groups(lists.get("cookies") or []),
    }


def _render_version(document, version, in_force):
    return render_template(
        "legal/page.html",
        page=document,
        version=version,
        title=legal_service.title_for(document, version),
        text=legal_service.text_for(version),
        in_force=in_force,
        scheduled=legal_service.scheduled_version(document),
        never_in_force=legal_service.never_in_force(document),
        has_history=len(legal_service.history(document)) > 1,
        now=utcnow(),
        # A version shows the lists it was published with, so an earlier
        # one reads as it did and the one in force changes only with a new
        # version.
        **_list_context(version),
    )


@legal_bp.route("/legal/<slug>", methods=["GET"])
def page(slug):
    document = _public_document(slug)
    version = legal_service.version_in_force(document)
    if version is None:
        abort(404)
    return _render_version(document, version, in_force=version)


@legal_bp.route("/legal/<slug>/versions", methods=["GET"])
def versions(slug):
    document = _public_document(slug)
    history = legal_service.history(document)
    if not history:
        abort(404)
    return render_template(
        "legal/versions.html",
        page=document,
        history=history,
        in_force=legal_service.version_in_force(document),
        never_in_force=legal_service.never_in_force(document),
        title=legal_service.title_for(document),
        now=utcnow(),
    )


@legal_bp.route("/legal/<slug>/versions/<int:number>", methods=["GET"])
def version(slug, number):
    document = _public_document(slug)
    found = legal_service.published_version(document, number)
    if found is None:
        abort(404)
    return _render_version(
        document, found, in_force=legal_service.version_in_force(document)
    )


# =====================================================================
# ADMIN, domain-specific management (the "plugin" screen)
# =====================================================================
def _document_or_404(document_id):
    document = legal_service.get_by_id(document_id)
    if document is None:
        abort(404)
    return document


def _version_or_404(document, version_id):
    found = legal_service.get_version(version_id)
    if found is None or found.document_id != document.id:
        abort(404)
    return found


def _document_form(form):
    return {
        "title": (form.get("title") or "").strip(),
        "slug": (form.get("slug") or "").strip(),
        "kind": (form.get("kind") or "other").strip(),
        "acceptance_required": bool(form.get("acceptance_required")),
    }


def _effective_on(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _version_form(form, locales):
    return {
        "texts": {
            locale: (form.get(f"title_{locale}"), form.get(f"content_{locale}"))
            for locale in locales
        },
        "change_summary": form.get("change_summary") or "",
        "effective_on": _effective_on(form.get("effective_on")),
        "requires_reacceptance": bool(form.get("requires_reacceptance")),
    }


def _render_document_form(document, data=None):
    return render_template(
        "legal/admin/form.html", page=document, data=data or {}, kinds=KINDS
    )


@legal_bp.route("/admin/legal", methods=["GET"])
@role_required(*PANEL_ROLES)
def admin_index():
    documents = legal_service.all_documents()
    rows = [
        {
            "document": d,
            "in_force": legal_service.version_in_force(d),
            "scheduled": legal_service.scheduled_version(d),
            "drafts": sum(1 for v in d.versions if v.is_draft),
            "lists_out_of_date": legal_service.lists_out_of_date(d),
        }
        for d in documents
    ]
    return render_template("legal/admin/list.html", rows=rows)


@legal_bp.route("/admin/legal/new", methods=["GET", "POST"])
@role_required(*PANEL_ROLES)
def admin_new():
    if request.method == "POST":
        data = _document_form(request.form)
        try:
            document = legal_service.create_document(**data)
        except LegalError as e:
            flash(str(e), "danger")
            return _render_document_form(None, data)
        flash(
            _("Added %(title)s. Write its first version.", title=document.title),
            "success",
        )
        return redirect(url_for("legal.admin_new_version", document_id=document.id))
    return _render_document_form(None)


@legal_bp.route("/admin/legal/<int:document_id>", methods=["GET"])
@role_required(*PANEL_ROLES)
def admin_document(document_id):
    document = _document_or_404(document_id)
    return render_template(
        "legal/admin/document.html",
        page=document,
        versions=sorted(
            document.versions,
            key=lambda v: (v.is_draft, v.number or 0, v.id),
            reverse=True,
        ),
        in_force=legal_service.version_in_force(document),
        never_in_force=legal_service.never_in_force(document),
        lists_out_of_date=legal_service.lists_out_of_date(document),
        counts=legal_service.acceptance_counts(document),
        now=utcnow(),
    )


@legal_bp.route("/admin/legal/<int:document_id>/edit", methods=["GET", "POST"])
@role_required(*PANEL_ROLES)
def admin_edit(document_id):
    document = _document_or_404(document_id)
    if request.method == "POST":
        data = _document_form(request.form)
        try:
            legal_service.update_document(document, **data)
        except LegalError as e:
            flash(str(e), "danger")
            return _render_document_form(document, data)
        flash(_("Updated %(title)s.", title=document.title), "success")
        return redirect(url_for("legal.admin_document", document_id=document.id))
    return _render_document_form(document)


@legal_bp.route("/admin/legal/<int:document_id>/delete", methods=["POST"])
@role_required(*PANEL_ROLES)
def admin_delete(document_id):
    document = _document_or_404(document_id)
    title = document.title
    try:
        legal_service.delete_document(document)
    except LegalError as e:
        flash(str(e), "danger")
        return redirect(url_for("legal.admin_index"))
    flash(_("Removed %(title)s.", title=title), "success")
    return redirect(url_for("legal.admin_index"))


def _version_editor(document, draft):
    """The draft editor: create a draft (draft None) or change one, and
    publish it when the second button was used."""
    locales = supported_locales()
    if request.method == "POST":
        data = _version_form(request.form, locales)
        try:
            saved = legal_service.save_draft(document, draft=draft, **data)
            if request.form.get("action") == "publish":
                legal_service.publish(saved, current_user.id)
                flash(
                    _(
                        "Published version %(number)s of %(title)s.",
                        number=saved.number,
                        title=document.title,
                    ),
                    "success",
                )
            else:
                flash(_("Draft saved."), "success")
        except LegalError as e:
            flash(str(e), "danger")
            return _render_version_form(document, draft, locales, data)
        return redirect(url_for("legal.admin_document", document_id=document.id))
    return _render_version_form(document, draft, locales)


def _render_version_form(document, draft, locales, data=None):
    if data is None:
        # A new draft starts from the latest text, published or not, so a
        # correction is a change to what is there rather than a rewrite.
        source = draft or (
            max(document.versions, key=lambda v: v.id) if document.versions else None
        )
        texts = {
            t.locale: (t.title, t.content) for t in (source.texts if source else [])
        }
        data = {
            "texts": texts,
            "change_summary": draft.change_summary if draft else "",
            "effective_on": (
                draft.effective_at.date() if draft and draft.effective_at else None
            ),
            "requires_reacceptance": draft.requires_reacceptance if draft else False,
        }
    return render_template(
        "legal/admin/version_form.html",
        page=document,
        draft=draft,
        locales=locales,
        data=data,
    )


@legal_bp.route("/admin/legal/<int:document_id>/versions/new", methods=["GET", "POST"])
@role_required(*PANEL_ROLES)
def admin_new_version(document_id):
    return _version_editor(_document_or_404(document_id), None)


@legal_bp.route(
    "/admin/legal/<int:document_id>/versions/<int:version_id>/edit",
    methods=["GET", "POST"],
)
@role_required(*PANEL_ROLES)
def admin_edit_version(document_id, version_id):
    document = _document_or_404(document_id)
    draft = _version_or_404(document, version_id)
    if not draft.is_draft:
        flash(
            _("A published version cannot change. Start a new version instead."),
            "danger",
        )
        return redirect(url_for("legal.admin_document", document_id=document.id))
    return _version_editor(document, draft)


@legal_bp.route(
    "/admin/legal/<int:document_id>/versions/<int:version_id>", methods=["GET"]
)
@role_required(*PANEL_ROLES)
def admin_version(document_id, version_id):
    document = _document_or_404(document_id)
    shown = _version_or_404(document, version_id)
    return render_template(
        "legal/admin/version.html",
        page=document,
        version=shown,
        in_force=legal_service.version_in_force(document),
        never_in_force=legal_service.never_in_force(document),
        counts=legal_service.acceptance_counts(document),
        now=utcnow(),
        **_list_context(shown),
    )


@legal_bp.route(
    "/admin/legal/<int:document_id>/versions/<int:version_id>/publish",
    methods=["POST"],
)
@role_required(*PANEL_ROLES)
def admin_publish(document_id, version_id):
    document = _document_or_404(document_id)
    draft = _version_or_404(document, version_id)
    try:
        legal_service.publish(draft, current_user.id)
    except LegalError as e:
        flash(str(e), "danger")
    else:
        flash(
            _(
                "Published version %(number)s of %(title)s.",
                number=draft.number,
                title=document.title,
            ),
            "success",
        )
    return redirect(url_for("legal.admin_document", document_id=document.id))


@legal_bp.route(
    "/admin/legal/<int:document_id>/versions/<int:version_id>/delete",
    methods=["POST"],
)
@role_required(*PANEL_ROLES)
def admin_delete_version(document_id, version_id):
    document = _document_or_404(document_id)
    draft = _version_or_404(document, version_id)
    try:
        legal_service.delete_draft(draft)
    except LegalError as e:
        flash(str(e), "danger")
    else:
        flash(_("Draft deleted."), "success")
    return redirect(url_for("legal.admin_document", document_id=document.id))
