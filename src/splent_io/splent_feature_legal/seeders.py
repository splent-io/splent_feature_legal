from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_legal.seeding import seed_documents

# A privacy notice and a cookie policy that name no organisation, so a new
# site starts with the pages its footer links to. Each version keeps, under
# these words, the services the features declare (register_third_party) or
# the cookies they set (register_cookie) as they were when it was seeded.
# The words claim nothing the site may not do: not that the list is
# complete, not terms that nobody seeded. The panel fills in who runs the
# site and how to reach them, as a new version.
#
# A product with its own wording seeds it from src/<product>/seeders.py,
# with a seeder that declares
# replaces = ("splent_io.splent_feature_legal.seeders",) and calls
# seeding.seed_documents (see seeding.py).
PRIVACY_POLICY_CONTENT = """\
<p><strong>Basic information on data protection (GDPR)</strong></p>
<ul>
<li><strong>Data controller.</strong> The organisation that runs this site, \
which you reach at the contact address the site gives.</li>
<li><strong>Purpose.</strong> To provide what you use this site for: your \
account, when you open one, and what you send through it.</li>
<li><strong>Legal basis.</strong> The performance of the service you ask \
for, and your consent where the site asks for it.</li>
<li><strong>Recipients.</strong> The outside services the features of this \
site declare are listed below, when there are any, each with the data it \
receives. The contact address of the site answers for every other \
recipient, and the authorities receive data when the law requires it.</li>
<li><strong>Your rights.</strong> You have the right to access, rectify and \
delete your data, and other rights, which you exercise by writing to the \
contact address of this site.</li>
</ul>
"""

COOKIE_POLICY_CONTENT = """\
<p>The cookies the features of this site declare are listed below: what \
each one is for, how long it lasts and who sets it. The contact address of \
the site answers for any other.</p>
"""

DOCUMENTS = [
    {
        "slug": "privacy-policy",
        "kind": "privacy",
        "title": "Privacy Policy",
        "versions": [{"texts": {"en": ("Privacy Policy", PRIVACY_POLICY_CONTENT)}}],
    },
    {
        "slug": "cookie-policy",
        "kind": "cookies",
        "title": "Cookie Policy",
        "versions": [{"texts": {"en": ("Cookie Policy", COOKIE_POLICY_CONTENT)}}],
    },
]


class LegalSeeder(BaseSeeder):
    def run(self):
        seed_documents(DOCUMENTS)
