from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_legal.models import LegalPage

# A privacy policy that names no organisation, so a new site starts with the
# page its footer links to. The panel fills in who runs the site and how to
# reach them. A product with its own wording seeds it from
# src/<product>/seeders.py, with a seeder that declares
# replaces = ("splent_io.splent_feature_legal",).
PRIVACY_POLICY_CONTENT = """\
<p><strong>Basic information on data protection (GDPR)</strong></p>
<ul>
<li><strong>Data controller.</strong> The organisation that runs this site.</li>
<li><strong>Purpose.</strong> To handle the messages, applications and \
requests you send through this site.</li>
<li><strong>Legal basis.</strong> Your explicit consent, given by ticking the \
privacy policy box.</li>
<li><strong>Recipients.</strong> Your data is not shared with third parties \
unless the law requires it, and it is stored securely.</li>
<li><strong>Your rights.</strong> You have the right to access, rectify and \
delete your data, and other rights, which you exercise by writing to the \
contact address of this site.</li>
</ul>
"""

PAGES = [
    {
        "slug": "privacy-policy",
        "title": "Privacy Policy",
        "content": PRIVACY_POLICY_CONTENT,
    },
]


class LegalSeeder(BaseSeeder):
    def run(self):
        self.seed(
            [
                LegalPage(
                    slug=p["slug"],
                    title=p["title"],
                    content=p["content"],
                    published=True,
                )
                for p in PAGES
            ]
        )
