"""A legal text's stored HTML reaches the page cleaned, and its title stays data.

The page printed its content with | safe, so anyone who could edit a legal
page could put a script on the public site. It now goes through the
framework's rich_text filter, which keeps the formatting an editor writes
and drops scripts, event handlers and javascript: links.

The panel shows each version's text with the same filter.

The delete button in the panel wrote the page's title inside its inline
confirm(), so a title with a quote ended the script's string and the rest of
the title ran as script. The title now travels in a data attribute the
confirm reads.
"""

from html.parser import HTMLParser

import pytest

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_legal.services import LegalService

# Ordinary formatting, then the three ways a stored body could run a script.
# Each hostile part carries a marker the page must not show.
BODY = (
    "<p>Plain <strong>bold</strong> and <em>italic</em> text with "
    '<a href="https://example.org/docs">a link</a>.</p>'
    "<ul><li>One item</li></ul>"
    '<script>document.title = "stored-script"</script>'
    '<img src="/static/photo.png" alt="A photo" '
    "onerror=\"alert('stored-onerror')\">"
    "<a href=\"javascript:alert('stored-js-link')\">A bad link</a>"
)

# What the cleaned body keeps, as the page writes it.
KEPT = (
    "<strong>bold</strong>",
    "<em>italic</em>",
    'href="https://example.org/docs"',
    "<li>One item</li>",
    'src="/static/photo.png"',
    "A bad link",
)

DROPPED = ("stored-script", "stored-onerror", "stored-js-link")

# A title that would end a single or a double quoted string, and the form.
TITLE = "Terms \"of\" use and what's ours </form><script>alert('title')</script>"


class _Forms(HTMLParser):
    """The attributes of every form on a page, decoded as a browser does."""

    def __init__(self):
        super().__init__()
        self.forms = []

    def handle_starttag(self, tag, attrs):
        if tag == "form":
            self.forms.append(dict(attrs))


def _form(html, action):
    parser = _Forms()
    parser.feed(html)
    return next(form for form in parser.forms if form.get("action") == action)


@pytest.fixture(autouse=True)
def _own_gate(no_access_policies):
    """The panel's own roles decide, with no access policy."""


def _page(test_client, title="Privacy policy", content=BODY, published=True):
    """A document with one version, published or a draft. Returns the ids
    of both."""
    with test_client.application.app_context():
        service = LegalService()
        document = service.create_document(title, slug="privacy-policy", kind="privacy")
        version = service.save_draft(
            document, {"en": (title, content)}, require_default_locale=False
        )
        if published:
            service.publish(version)
        return document.id, version.id


def _sign_in_as_admin(test_client):
    with test_client.application.app_context():
        user = UserRepository().create(
            email="stored-html-legal@example.com",
            password="analytical",
            active=True,
            role="admin",
        )
        user_id = user.id
    with test_client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def test_the_public_page_cleans_the_stored_content(test_client):
    _page(test_client)
    response = test_client.get("/legal/privacy-policy")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for kept in KEPT:
        assert kept in html
    for marker in DROPPED:
        assert marker not in html


def test_the_panel_cleans_the_stored_content(test_client):
    document_id, version_id = _page(test_client, published=False)
    _sign_in_as_admin(test_client)
    response = test_client.get(f"/admin/legal/{document_id}/versions/{version_id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for kept in KEPT:
        assert kept in html
    for marker in DROPPED:
        assert marker not in html


def test_the_delete_confirm_reads_a_quoted_title_as_data(test_client):
    # Only a document that never published a version can be deleted.
    page_id, _version_id = _page(
        test_client, title=TITLE, content="<p>Terms</p>", published=False
    )
    _sign_in_as_admin(test_client)
    response = test_client.get("/admin/legal")
    assert response.status_code == 200
    form = _form(response.get_data(as_text=True), f"/admin/legal/{page_id}/delete")
    # The script is the same whatever the title, and the title is its text.
    assert "onsubmit" not in form  # the framework's data-confirm asks
    assert form["data-confirm"] == f"Remove {TITLE}?"
