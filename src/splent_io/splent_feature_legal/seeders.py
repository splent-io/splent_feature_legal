from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_legal.models import LegalPage

# DiversoLab privacy policy, migrated from the WordPress site and cleaned to
# semantic HTML.
PRIVACY_POLICY_CONTENT = """\
<p><strong>Basic Information on Data Protection (GDPR)</strong></p>
<ul>
<li><strong>Data Controller.</strong> DIVERSO LAB, Universidad de Sevilla.</li>
<li><strong>Purpose.</strong> To manage your application for open positions, \
internships, or collaboration opportunities within our research group.</li>
<li><strong>Legitimation.</strong> Your explicit consent given by checking the \
privacy policy box.</li>
<li><strong>Recipients.</strong> Your data will not be shared with third \
parties unless legally required. The data will be stored securely.</li>
<li><strong>Your Rights.</strong> You have the right to access, rectify, and \
delete your data, as well as other rights, by contacting us at \
<a href="mailto:diversolab@us.es">diversolab@us.es</a>.</li>
<li><strong>Additional Information.</strong> For more detailed information, \
you can consult the official Privacy Policy of the Universidad de Sevilla at \
<a href="https://www.us.es/proteccion-datos">https://www.us.es/proteccion-datos</a>.</li>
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
