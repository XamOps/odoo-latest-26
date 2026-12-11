import base64

from odoo import models
from odoo.tools import file_open


class ThemeUtils(models.AbstractModel):
    _inherit = 'theme.utils'

    def _theme_xammer_post_copy(self, mod):
        """Called by Odoo after the theme is applied to a website."""
        website = self.env['website'].get_current_website()
        with file_open('theme_xammer/static/root/fevicon.png', 'rb') as favicon:
            website.favicon = base64.b64encode(favicon.read())
