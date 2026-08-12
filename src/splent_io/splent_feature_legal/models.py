from datetime import datetime

from splent_framework.db import db


class LegalPage(db.Model):
    """A legal page (privacy policy, terms, cookies...) served at /legal/<slug>."""

    __tablename__ = "legal_page"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(255), nullable=False, unique=True, index=True)
    title = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, default="")  # rich text / HTML
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
    published = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f"LegalPage<{self.slug}>"
