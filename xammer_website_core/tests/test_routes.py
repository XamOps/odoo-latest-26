import json

from lxml import html

from odoo.tests import HttpCase, tagged

from odoo.addons.xammer_website_core.controllers.main import PAGES


@tagged('post_install', '-at_install', 'xammer_website_core')
class TestXammerRoutes(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env['website'].get_current_website()
        cls.base = cls.website.get_base_url()

    def _get(self, path, **kw):
        return self.url_open(path, allow_redirects=False, **kw)

    def _doc(self, path):
        res = self._get(path)
        self.assertEqual(res.status_code, 200, path)
        return html.fromstring(res.content)

    def test_theme_applied(self):
        self.assertEqual(self.website.theme_id.name, 'theme_xammer')

    def test_all_pages_render(self):
        self.assertEqual(len(PAGES), 58)
        for path, page in PAGES.items():
            with self.subTest(path=path):
                doc = self._doc(path)
                self.assertEqual(doc.findtext('.//title'), page['title'])
                self.assertEqual(doc.xpath('//link[@rel="canonical"]/@href'), [self.base + path])
                self.assertEqual(doc.xpath('//meta[@name="description"]/@content'), [page['description']])
                self.assertEqual(doc.xpath('//meta[@property="og:url"]/@content'), [self.base + path])
                self.assertEqual(len(doc.xpath('//header[@id="xm-header"]')), 1)
                self.assertEqual(len(doc.xpath('//footer[hasclass("footer")]')), 1)
                self.assertFalse(doc.xpath('//header[@id="top"]'), 'Odoo header must not render')
                ld = doc.xpath('//script[@type="application/ld+json"]/text()')
                self.assertEqual(len(ld), len(page['jsonld']))
                for item in ld:
                    json.loads(item)
                    if self.base != 'https://xammer.com':
                        self.assertNotIn('https://xammer.com/', item, 'origin must follow the website base URL')

    def test_slashless_url_redirects(self):
        res = self._get('/about?utm_source=x')
        self.assertEqual(res.status_code, 301)
        self.assertTrue(res.headers['Location'].endswith('/about/?utm_source=x'))

    def test_unknown_urls_are_404(self):
        for path in ('/does-not-exist', '/does-not-exist/', '/services/unknown/', '/case-studies/unknown/'):
            with self.subTest(path=path):
                res = self._get(path)
                self.assertEqual(res.status_code, 404)
                doc = html.fromstring(res.content)
                self.assertTrue(doc.xpath('//div[hasclass("xm-not-found")]'))
                self.assertEqual(doc.xpath('//meta[@name="robots"]/@content'), ['noindex, nofollow'])

    def test_active_nav_link(self):
        doc = self._doc('/about/')
        active = doc.xpath('//a[contains(@class, "navbar__link--active")]/@href')
        self.assertEqual(active, ['/about/'])

    def test_contact_form_is_visual_only(self):
        doc = self._doc('/contact/')
        form = doc.xpath('//form[@data-xm-visual-form="contact"]')[0]
        self.assertEqual(form.get('action'), '#')
        self.assertNotIn('Message Sent', html.tostring(doc, encoding='unicode'))
        self.assertEqual(len(doc.xpath('//p[hasclass("contact__faq-a")]')), 4)

    def test_assets(self):
        self.assertEqual(self._get('/images/hero-img.jpg').status_code, 200)
        self.assertEqual(self._get('/logo.svg').status_code, 200)
        self.assertEqual(self._get('/fevicon.png').status_code, 200)
        self.assertEqual(self._get('/images/missing.png').status_code, 404)
        self.assertEqual(self._get('/images/..%2F..%2F__manifest__.py').status_code, 404)

    def test_no_google_fonts(self):
        doc = self._doc('/')
        css_url = doc.xpath('//link[@rel="stylesheet"]/@href')[0]
        css = self._get(css_url).text
        self.assertNotIn('fonts.googleapis.com', css)
        self.assertIn('inter-latin-var.woff2', css)
