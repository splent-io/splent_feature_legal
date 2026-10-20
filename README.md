# splent_feature_legal

The `legal` feature of a [SPLENT](https://splent.io) product line.

A SPLENT feature is a Python package that a product composes with others:
its models, routes, services, templates and hooks are registered when the
product starts. What this feature provides and requires is listed in the
`[tool.splent.contract]` section of `pyproject.toml`, which
`splent feature:contract --write` keeps in sync with the source.

## What it does

The legal pages of the site, such as the privacy policy, the terms of use
or the cookie policy. Each published page is served at `/legal/<slug>` and
gets a link in the footer through the `layout.footer` hook. A page that is
not published answers 404 and has no footer link.

The panel manages the pages at `/admin/legal`, where they are added, edited
and deleted.

## Access

The published pages and their footer links are public. The screens under
`/admin/legal` open to accounts with the `admin` or `staff` role, and the
sidebar shows their link to those accounts only. Any other signed-in
account gets 403, and a visitor who is not signed in is sent to the login
page.

The roles are `PANEL_ROLES` in `routes.py`. No setting changes them, and a
refinement cannot replace these views, because a route it adds may not
repeat one of theirs. Another feature can decide for these screens instead
by registering an access policy for the prefix `legal.admin` with
`register_access_policy` (splent_framework 1.20.0), for example to let a
group of accounts manage only this section. The policy answers True to let
an account in, False to refuse it, or None to leave the decision to the
roles. The sidebar link follows the roles alone, so an account a policy lets
in opens the screens by their address.

The `staff` role opens every panel screen that asks for `PANEL_ROLES`, not
only this one, so give it to an account trusted with all of them. An
account meant to manage only this section keeps the `user` role and gets in
through a policy.

## Use it in a product

```bash
splent feature:add splent_feature_legal
```

## Develop

```bash
splent feature:test splent_feature_legal
splent feature:contract splent_feature_legal
```

## Release

```bash
splent feature:release splent_feature_legal --dry-run --bump patch
splent feature:release splent_feature_legal
```

The first command rehearses the release and changes nothing. The second
publishes it to the git forge and to PyPI, and a PyPI version is permanent.
