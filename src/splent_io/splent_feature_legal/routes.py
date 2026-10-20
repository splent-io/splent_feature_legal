from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from splent_io.splent_feature_legal import legal_bp
from splent_io.splent_feature_legal.models import LegalPage
from splent_framework.decorators.decorators import role_required
from splent_framework.db import db
from splent_framework.services.service_locator import service_proxy
from splent_framework.utils.text import slugify

# Only the panel's accounts manage this content, staff included (as in media).
PANEL_ROLES = ("admin", "staff")

legal_service = service_proxy("LegalService")


# =====================================================================
# PUBLIC
# =====================================================================
@legal_bp.route("/legal/<slug>", methods=["GET"])
def page(slug):
    legal_page = legal_service.get_published_by_slug(slug)
    if legal_page is None:
        abort(404)
    return render_template("legal/page.html", page=legal_page)


# =====================================================================
# ADMIN — domain-specific management (the "plugin" screen)
# =====================================================================
def _slugify(value):
    return slugify(value) or "page"


def _unique_slug(value, exclude_id=None):
    base = _slugify(value)
    slug, i = base, 2
    while True:
        q = LegalPage.query.filter_by(slug=slug)
        if exclude_id:
            q = q.filter(LegalPage.id != exclude_id)
        if not q.first():
            return slug
        slug, i = f"{base}-{i}", i + 1


def _form_to_data(form):
    return {
        "title": (form.get("title") or "").strip(),
        "slug": (form.get("slug") or "").strip(),
        "content": (form.get("content") or "").strip(),
        "published": bool(form.get("published")),
    }


@legal_bp.route("/admin/legal", methods=["GET"])
@role_required(*PANEL_ROLES)
def admin_index():
    pages = LegalPage.query.order_by(LegalPage.title.asc()).all()
    return render_template("legal/admin/list.html", pages=pages)


@legal_bp.route("/admin/legal/new", methods=["GET", "POST"])
@role_required(*PANEL_ROLES)
def admin_new():
    if request.method == "POST":
        data = _form_to_data(request.form)
        if not data["title"]:
            flash("Title is required.", "danger")
            return redirect(url_for("legal.admin_new"))
        data["slug"] = _unique_slug(data["slug"] or data["title"])
        db.session.add(LegalPage(**data))
        db.session.commit()
        flash(f"Added {data['title']}.", "success")
        return redirect(url_for("legal.admin_index"))
    return render_template("legal/admin/form.html", page=None)


@legal_bp.route("/admin/legal/<int:page_id>/edit", methods=["GET", "POST"])
@role_required(*PANEL_ROLES)
def admin_edit(page_id):
    legal_page = LegalPage.query.get_or_404(page_id)
    if request.method == "POST":
        data = _form_to_data(request.form)
        if not data["title"]:
            flash("Title is required.", "danger")
            return redirect(url_for("legal.admin_edit", page_id=page_id))
        data["slug"] = _unique_slug(
            data["slug"] or data["title"], exclude_id=legal_page.id
        )
        for key, value in data.items():
            setattr(legal_page, key, value)
        db.session.commit()
        flash(f"Updated {legal_page.title}.", "success")
        return redirect(url_for("legal.admin_index"))
    return render_template("legal/admin/form.html", page=legal_page)


@legal_bp.route("/admin/legal/<int:page_id>/delete", methods=["POST"])
@role_required(*PANEL_ROLES)
def admin_delete(page_id):
    legal_page = LegalPage.query.get_or_404(page_id)
    title = legal_page.title
    db.session.delete(legal_page)
    db.session.commit()
    flash(f"Removed {title}.", "success")
    return redirect(url_for("legal.admin_index"))
