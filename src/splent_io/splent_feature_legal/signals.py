"""
Signals of splent_feature_legal.

``legal-document-published``
    Sent when a version of a legal document is published, with
    ``document``, ``version`` and ``requires_reacceptance``. The version is
    stored and final by then. Its ``effective_at`` says when it comes into
    force, which may be later: a feature that tells the accounts about the
    change (a mail, a banner) listens here.

legal listens to two of auth's signals:

``user-registered``
    The sign-up form carries the acceptance box legal registered on it (see
    forms.py) under ``legal_acceptance``: the token of the versions the form
    showed, which the form already checked against the versions to accept.
    Those versions are recorded as accepted by the new account, through the
    signup channel.

``user-deleting``
    An account's acceptances go with it, in the same transaction.
"""

from splent_framework.signals.signal_utils import connect_signal, define_signal

from splent_io.splent_feature_legal.models import LegalAcceptance

FEATURE = "splent_feature_legal"

legal_document_published = define_signal("legal-document-published", FEATURE)


@connect_signal("user-registered", FEATURE)
def record_the_signup_acceptance(sender, user, **kwargs):
    from splent_io.splent_feature_legal.services import (
        ACCEPTANCE_FIELD,
        LegalService,
    )

    token = kwargs.get(ACCEPTANCE_FIELD)
    if not token:
        return

    service = LegalService()
    service.record_acceptance(user.id, service.ids_in_token(token), "signup")


@connect_signal("user-deleting", FEATURE)
def forget_the_acceptances(sender, user, session, **kwargs):
    for acceptance in session.query(LegalAcceptance).filter_by(user_id=user.id).all():
        session.delete(acceptance)
