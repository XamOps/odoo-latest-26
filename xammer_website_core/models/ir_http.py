from odoo import models
from odoo.http import request


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _serve_page(cls):
        """Return a real 404 for unknown URLs ending with a slash.

        Odoo answers ``/unknown/`` with a 301 to ``/unknown`` and only then a
        404. Xammer URLs all end with a slash, so the redirect is kept only
        when a website page exists at the slash-less URL.
        """
        path = request.httprequest.path
        if path != '/' and path.endswith('/'):
            pages = request.env['website.page'].sudo()
            domain = [('url', 'in', [path, path[:-1]])] + request.website.website_domain()
            if not pages.search_count(domain, limit=1):
                return False
        return super()._serve_page()
