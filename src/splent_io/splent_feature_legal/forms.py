"""The acceptance box, on the sign-up form and on the acceptance page.

``LegalAcceptanceField`` is a checkbox whose value is the token of the
versions it showed (see LegalService.acceptance_token). It is required while
there is something to accept, and refused when the versions to accept
changed between showing the form and posting it, so what an account accepts
is always what it was shown. With nothing to accept it draws nothing and
asks for nothing.

legal registers one on signup's form (``register_signup_field``, see
__init__.py), and its value reaches auth's user-registered, where
signals.py records the acceptance. Another feature that opens accounts (an
identity provider's "complete your sign-up" page) does not import this
module: it asks LegalService, through the service locator, for the same box
as HTML (``acceptance_box``), checks what was posted
(``acceptance_error``) and records it once the account exists
(``accept_token``).
"""

from flask import url_for
from flask_babel import gettext as _
from flask_babel import lazy_gettext as _l
from flask_wtf import FlaskForm
from markupsafe import Markup, escape
from wtforms import Field, HiddenField, SubmitField
from wtforms.validators import ValidationError
from wtforms.widgets import html_params


def _service():
    from splent_io.splent_feature_legal.services import LegalService

    return LegalService()


def _document_link(service, version) -> Markup:
    title = service.title_for(version.document, version)
    label = _("%(title)s (version %(number)s)", title=title, number=version.number)
    href = url_for("legal.version", slug=version.document.slug, number=version.number)
    # A new tab, so the form and what was typed in it stay where they were.
    return Markup('<a href="{}" target="_blank" rel="noopener">{}</a>').format(
        href, label
    )


def acceptance_sentence(versions) -> Markup:
    """What ticking the box says, with a link to each version.

    The privacy notice is read and the other documents are accepted:
    "I have read: Privacy notice (version 3). I accept: Terms of use
    (version 2)." Empty when there is nothing to accept.
    """
    if not versions:
        return Markup("")
    service = _service()
    read, accept = [], []
    for version in versions:
        link = _document_link(service, version)
        (read if version.document.kind == "privacy" else accept).append(link)
    parts = []
    if read:
        parts.append(
            Markup(escape(_("I have read: %(documents)s.")))
            % {"documents": Markup(", ").join(read)}
        )
    if accept:
        parts.append(
            Markup(escape(_("I accept: %(documents)s.")))
            % {"documents": Markup(", ").join(accept)}
        )
    return Markup(" ").join(parts)


class AcceptanceLabel:
    """The box's label, written each time the form is drawn, from the
    versions to accept at that moment."""

    def __html__(self):
        return str(acceptance_sentence(_service().documents_to_accept()))

    def __str__(self):
        return Markup(self.__html__()).striptags()


class AcceptanceCheckbox:
    """A checkbox carrying the token of the versions to accept, or nothing
    at all when there are none."""

    input_type = "checkbox"

    def __call__(self, field, **kwargs):
        token = field.current_token()
        if not token:
            return Markup("")
        kwargs.setdefault("id", field.id)
        if field.raw_data and field.raw_data[0] == token:
            kwargs["checked"] = True
        return Markup(
            "<input {}>".format(
                html_params(name=field.name, type="checkbox", value=token, **kwargs)
            )
        )


class LegalAcceptanceField(Field):
    """The acceptance box. Its data is the token it posted, or ""."""

    widget = AcceptanceCheckbox()

    def __init__(self, label=None, validators=None, **kwargs):
        super().__init__(
            label if label is not None else AcceptanceLabel(), validators, **kwargs
        )
        self._token = None

    def offer(self, versions) -> None:
        """Ask for ``versions`` rather than every document to accept: the
        acceptance page asks an account only for what it has pending."""
        from splent_io.splent_feature_legal.services import LegalService

        self._token = LegalService.acceptance_token(versions)

    def current_token(self) -> str:
        """The token of the versions to accept now, asked once per form."""
        if self._token is None:
            self._token = _service().current_token()
        return self._token

    def process_formdata(self, valuelist):
        self.data = valuelist[0] if valuelist else ""

    def _value(self):
        return self.data or ""

    def pre_validate(self, form):
        token = self.current_token()
        error = _service().acceptance_error(self.data, token)
        if not token or error:
            # Nothing to accept (nothing was drawn, and nothing is recorded),
            # or a box that does not count.
            self.data = ""
        if error:
            raise ValidationError(error)


class AcceptForm(FlaskForm):
    """The page an account meets when it has something to accept."""

    legal_acceptance = LegalAcceptanceField(
        _l("I have read and accept the texts above.")
    )
    next = HiddenField()
    submit = SubmitField(_l("Accept and continue"))
