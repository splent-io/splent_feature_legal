"""What the features of a product tell legal: the third parties and the
cookies they use, and the pages an account must reach before accepting.

Each feature declares, from its ``init_feature``, the outside services it
sends data to (an identity provider, a deposit service, a CDN) and the
cookies it sets. The privacy notice then lists those third parties and the
cookie policy lists those cookies, without anyone keeping a copy by hand
that drifts from the code::

    register_third_party(
        "zenodo",
        "Zenodo (CERN)",
        purpose=_l("Publishes the datasets you deposit and gives them a DOI."),
        data=[_l("Names, affiliations and ORCID iDs of the authors")],
        country="Switzerland",
        legal_basis=_l("Performance of the deposit you ask for"),
        privacy_url="https://about.zenodo.org/privacy-policy/",
        hosts=["zenodo.org"],
    )
    register_cookie(
        "remember_token",
        category="necessary",
        purpose=_l("Keeps you signed in when you ask the site to remember you."),
        duration=_l("1 year"),
    )

A feature whose page an account must still open while it has a legal text
to accept (deleting the account or exporting its data, which are its rights
whether it accepts or not, or choosing the language it reads in) keeps that
page open::

    register_gate_exemption("profile.delete_account")

legal is optional in the product line, so a feature that declares never
imports this module with an import statement (that would make legal a
requirement of its contract). It looks it up by name and does nothing when
the product has no legal::

    import importlib

    def _legal_registry():
        try:
            return importlib.import_module("splent_io.splent_feature_legal.registry")
        except ModuleNotFoundError as e:
            if e.name and "splent_io.splent_feature_legal.registry".startswith(e.name):
                return None
            raise

Like the other registries, it is filled once at startup and read while
serving. Registering a key again replaces the entry, so an app built twice
in one process (the tests) does not list a cookie twice. Every text may be a
string, a lazy string or a function without arguments, read when a page
shows it.
"""

import re
import sys
from dataclasses import dataclass

#: What a cookie is for, the choices a consent banner offers.
#: necessary: the site does not work without it (a session, a sign-in).
#: preferences: remembers a choice the visitor made (a language, a theme).
#: analytics: measures how the site is used.
COOKIE_CATEGORIES = ("necessary", "preferences", "analytics")

# A host as a browser asks for it: no scheme, no path, no port. A leading
# "*." covers the subdomains.
_HOST = re.compile(
    r"^(\*\.)?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
)

_FEATURE = re.compile(r"^splent_io\.(splent_feature_\w+)")


@dataclass(frozen=True)
class ThirdParty:
    key: str
    name: object
    purpose: object
    data: tuple
    country: object
    legal_basis: object
    privacy_url: str
    hosts: tuple
    feature: str


@dataclass(frozen=True)
class Cookie:
    name: object
    category: str
    purpose: object
    duration: object
    third_party: str
    feature: str


_third_parties: dict[str, ThirdParty] = {}
_cookies: dict[object, Cookie] = {}
_gate_exemptions: set[str] = set()


def _caller_feature(depth: int = 2) -> str:
    """The feature whose code called the register function."""
    module = sys._getframe(depth).f_globals.get("__name__", "") or ""
    match = _FEATURE.match(module)
    return match.group(1) if match else module


def _text(value) -> str:
    """A declared text as it reads now: a function is called, a lazy string
    is translated."""
    if callable(value):
        value = value()
    return "" if value is None else str(value)


def register_third_party(
    key: str,
    name,
    *,
    purpose,
    data=(),
    country="",
    legal_basis="",
    privacy_url: str = "",
    hosts=(),
    feature: str | None = None,
) -> None:
    """Declare an outside service the feature sends personal data to.

    Args:
        key: stable identifier (``"orcid"``). A cookie of this service names
            it in ``third_party``, and registering it again replaces it.
        name: who it is, as the privacy notice names it.
        purpose: what the site uses it for.
        data: what it receives, one item per kind of data (the visitor's IP
            address, the name and ORCID iD of an author...).
        country: where it processes the data, for international transfers.
        legal_basis: why the site may send it (consent, the performance of
            a contract, a legitimate interest...).
        privacy_url: its own privacy policy.
        hosts: the hosts the browser or the server contacts
            (``"pub.orcid.org"``), for the content security policy and for a
            test that no page contacts an undeclared one.
        feature: the declaring feature. Taken from the caller's package when
            left out.

    Raises:
        ValueError: on an empty key, name or purpose, or a host that is not
            a bare host name.
    """
    if not isinstance(key, str) or not key.strip():
        raise ValueError("A third party needs a non-empty key.")
    if not name or not purpose:
        raise ValueError(f"Third party {key!r} needs a name and a purpose.")
    hosts = tuple(hosts)
    for host in hosts:
        if not isinstance(host, str) or not _HOST.match(host):
            raise ValueError(
                f"Third party {key!r}: {host!r} is not a host name. Give the "
                "host alone, such as 'pub.orcid.org', without a scheme or a path."
            )
    _third_parties[key] = ThirdParty(
        key=key,
        name=name,
        purpose=purpose,
        data=tuple(data),
        country=country,
        legal_basis=legal_basis,
        privacy_url=privacy_url or "",
        hosts=hosts,
        feature=feature or _caller_feature(),
    )


def register_cookie(
    name,
    *,
    category: str,
    purpose,
    duration,
    third_party: str | None = None,
    feature: str | None = None,
) -> None:
    """Declare a cookie the feature sets, or makes a third party set.

    Args:
        name: the cookie's name, or a function that returns it when the name
            comes from configuration (a session cookie a product renames).
        category: one of :data:`COOKIE_CATEGORIES`.
        purpose: what it is for.
        duration: how long it lasts (``"1 year"``, ``"Until you close the
            browser"``).
        third_party: the key of the registered third party that sets or
            reads it, when it is not the site's own.
        feature: the declaring feature. Taken from the caller's package when
            left out.

    Raises:
        ValueError: on an empty name or purpose, or an unknown category.
    """
    if not name or not purpose:
        raise ValueError("A cookie needs a name and a purpose.")
    if category not in COOKIE_CATEGORIES:
        raise ValueError(
            f"Cookie {name!r}: category must be one of "
            f"{', '.join(COOKIE_CATEGORIES)}, not {category!r}."
        )
    _cookies[name] = Cookie(
        name=name,
        category=category,
        purpose=purpose,
        duration=duration,
        third_party=third_party or "",
        feature=feature or _caller_feature(),
    )


def register_gate_exemption(endpoint: str) -> None:
    """Keep ``endpoint`` open to an account that has a legal text to accept.

    legal sends such an account to /legal/accept before any other page. An
    endpoint registered here stays open: a page where the account exercises
    its rights without accepting (deleting itself, exporting its data), or
    one it needs to read the texts (the language switcher).

    Args:
        endpoint: the Flask endpoint, ``blueprint.view`` (``"profile.delete"``).

    Raises:
        ValueError: on an empty endpoint.
    """
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError("A gate exemption needs an endpoint name.")
    _gate_exemptions.add(endpoint.strip())


def gate_exemptions() -> frozenset[str]:
    """The endpoints the features keep open to an account with a legal text
    to accept."""
    return frozenset(_gate_exemptions)


def third_parties() -> list[dict]:
    """Every declared third party, as it reads now, sorted by name."""
    entries = [
        {
            "key": party.key,
            "name": _text(party.name),
            "purpose": _text(party.purpose),
            "data": [_text(item) for item in party.data],
            "country": _text(party.country),
            "legal_basis": _text(party.legal_basis),
            "privacy_url": party.privacy_url,
            "hosts": list(party.hosts),
            "feature": party.feature,
        }
        for party in _third_parties.values()
    ]
    return sorted(entries, key=lambda entry: (entry["name"].lower(), entry["key"]))


def cookies() -> list[dict]:
    """Every declared cookie, as it reads now, by category and then name.

    ``provider`` is the name of the third party that sets it, or empty for
    the site's own.
    """
    parties = {party.key: _text(party.name) for party in _third_parties.values()}
    entries = [
        {
            "name": _text(cookie.name),
            "category": cookie.category,
            "purpose": _text(cookie.purpose),
            "duration": _text(cookie.duration),
            "third_party": cookie.third_party,
            "provider": parties.get(cookie.third_party, cookie.third_party),
            "feature": cookie.feature,
        }
        for cookie in _cookies.values()
    ]
    order = {category: i for i, category in enumerate(COOKIE_CATEGORIES)}
    return sorted(
        entries, key=lambda entry: (order[entry["category"]], entry["name"].lower())
    )


def third_party_hosts() -> list[str]:
    """Every host a declared third party is reached at, once each, sorted."""
    return sorted({host for party in _third_parties.values() for host in party.hosts})


def clear_registry() -> None:
    """Forget every declaration. For tests."""
    _third_parties.clear()
    _cookies.clear()
    _gate_exemptions.clear()
