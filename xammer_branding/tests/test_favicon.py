# -*- coding: utf-8 -*-
import io

from PIL import Image

from odoo.tests import HttpCase, tagged

ICON = '/xammer_branding/static/img/favicon.ico'
SVG = '/xammer_branding/static/img/favicon.svg'


@tagged('post_install', '-at_install')
class TestFavicon(HttpCase):

    def test_login_page_uses_xammer_icon(self):
        response = self.url_open('/web/login')
        self.assertIn('href="%s"' % ICON, response.text)
        self.assertIn('href="%s"' % SVG, response.text)
        self.assertNotIn('/web/static/img/favicon.ico', response.text)

    def test_backend_uses_xammer_icon(self):
        self.authenticate('admin', 'admin')
        response = self.url_open('/odoo')
        self.assertIn('href="%s"' % ICON, response.text)
        self.assertIn('href="%s"' % SVG, response.text)

    def test_icon_is_served(self):
        response = self.url_open(ICON)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\x00\x00\x01\x00'), "valid ICO header")

    def test_icons_have_no_background(self):
        """No white (or any) background: corners are fully transparent and nothing is opaque white."""
        for path in (ICON, '/xammer_branding/static/img/favicon.png'):
            response = self.url_open(path)
            image = Image.open(io.BytesIO(response.content)).convert('RGBA')
            width, height = image.size
            corners = [image.getpixel(c)[3] for c in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))]
            self.assertEqual(corners, [0, 0, 0, 0], path)
            pixels = list(image.getdata())
            self.assertFalse(any(p[3] > 0 and min(p[:3]) > 128 for p in pixels), "no light pixels: " + path)
            self.assertTrue(any(p[3] == 255 and max(p[:3]) == 0 for p in pixels), "the X is black: " + path)

    def test_svg_adapts_to_the_theme_without_a_background(self):
        response = self.url_open(SVG)
        self.assertEqual(response.status_code, 200)
        self.assertIn('image/svg+xml', response.headers['Content-Type'])
        svg = response.text
        self.assertIn('fill: #000', svg)
        self.assertIn('prefers-color-scheme: dark', svg)
        self.assertIn('fill: #fff', svg)
        self.assertNotIn('<rect', svg, "no background rectangle")
        self.assertEqual(svg.count('<path'), 1)
