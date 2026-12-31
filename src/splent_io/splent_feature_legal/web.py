from flask import render_template
from markupsafe import Markup

from splent_io.splent_feature_legal.forms import acceptance_sentence


def draw_acceptance_box(versions, token: str, name: str, error: str | None) -> Markup:
    """The acceptance box of ``versions``, which posts ``token`` as ``name``."""
    return Markup(
        render_template(
            "legal/_acceptance_box.html",
            name=name,
            token=token,
            sentence=acceptance_sentence(versions),
            error=error,
        )
    )
