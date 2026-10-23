from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_legal.seeding import seed_documents

# A privacy notice and a cookie policy that name no organisation, so a new
# site starts with the pages its footer links to. The privacy notice lists
# the services the features declare (register_third_party) and the cookie
# policy the cookies they set (register_cookie), under these words. The
# panel fills in who runs the site and how to reach them, as a new version.
#
# A product with its own wording seeds it from src/<product>/seeders.py,
# with a seeder that declares
# replaces = ("splent_io.splent_feature_legal.seeders",) and calls
# seeding.seed_documents (see seeding.py).
PRIVACY_POLICY_CONTENT = """\
<p><strong>Basic information on data protection (GDPR)</strong></p>
<ul>
<li><strong>Data controller.</strong> The organisation that runs this site.</li>
<li><strong>Purpose.</strong> To handle the messages, applications and \
requests you send through this site.</li>
<li><strong>Legal basis.</strong> Your consent, or the performance of the \
terms you accept when you open an account.</li>
<li><strong>Recipients.</strong> Only the services this notice lists below, \
each with the data it receives, and the authorities when the law requires it.</li>
<li><strong>Your rights.</strong> You have the right to access, rectify and \
delete your data, and other rights, which you exercise by writing to the \
contact address of this site.</li>
</ul>
"""

COOKIE_POLICY_CONTENT = """\
<p>This site uses the cookies listed below: what each one is for, how long \
it lasts and who sets it.</p>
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
