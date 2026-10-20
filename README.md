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

A product cannot change these roles. No setting reads them, and a
refinement can override the templates and the hooks but not the gate on
these routes, so opening the screens to another role takes a change to this
feature.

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
