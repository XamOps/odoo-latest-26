# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged

ICON = '/xammer_branding/static/img/favicon.ico'


@tagged('post_install', '-at_install')
class TestFavicon(HttpCase):

    def test_login_page_uses_xammer_icon(self):
        response = self.url_open('/web/login')
        self.assertIn('href="%s"' % ICON, response.text)
        self.assertNotIn('/web/static/img/favicon.ico', response.text)

    def test_backend_uses_xammer_icon(self):
        self.authenticate('admin', 'admin')
        response = self.url_open('/odoo')
        self.assertIn('href="%s"' % ICON, response.text)

    def test_icon_is_served(self):
        response = self.url_open(ICON)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\x00\x00\x01\x00'), "valid ICO header")
