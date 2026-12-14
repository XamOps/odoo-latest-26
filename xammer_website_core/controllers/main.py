import json
import re
from pathlib import PurePosixPath

from markupsafe import Markup

from odoo import http
from odoo.http import request
from odoo.tools import file_open

from odoo.addons.website.controllers.main import Website

with file_open('xammer_website_core/data/pages.json') as _f:
    _DATA = json.load(_f)

SITE_META = _DATA['site_meta']
PAGES = _DATA['pages']
PAGE_ROUTES = [path for path in PAGES if path != '/']

THEME = 'theme_xammer'
# Absolute URLs in the captured metadata use the production origin; they are
# rewritten to the current website's base URL at render time.
_ORIGIN_RE = re.compile(r'https://xammer\.com(?=[/"#?]|$)')
_ASSET_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.svg', '.webp', '.gif')
_ASSET_MAX_AGE = 7 * 24 * 3600


def _is_xammer_website():
    return request.website.sudo().theme_id.name == THEME


def _with_base(value, base):
    if isinstance(value, str):
        return _ORIGIN_RE.sub(base, value)
    if isinstance(value, dict):
        return {key: _with_base(val, base) for key, val in value.items()}
    if isinstance(value, list):
        return [_with_base(val, base) for val in value]
    return value


def _json_ld(text):
    # Content of a <script> element: only "</" can end it early.
    return Markup(text.replace('</', '<\\/'))


def render_xammer_page(path):
    page = PAGES[path]
    base = request.website.get_base_url()
    seo = _with_base(page, base)
    values = {
        'title': seo['title'],
        'website_meta_description': seo['description'],
        'website_meta_keywords': seo['keywords'] or None,
        'xm_seo': {
            'canonical': seo['canonical'],
            'meta_title': seo['meta_title'],
            'robots': seo['robots'],
            'author': seo['author'],
            'website_meta': {
                'opengraph_meta': seo['opengraph'],
                'twitter_meta': seo['twitter'],
            },
            'jsonld': [_json_ld(item) for item in seo['jsonld']],
        },
        'xm_site_meta': SITE_META,
    }
    return request.render(page['template'], values)


class XammerWebsite(http.Controller):

    @http.route(PAGE_ROUTES, type='http', auth='public', website=True, sitemap=False, readonly=True)
    def xammer_page(self, **kwargs):
        if not _is_xammer_website():
            raise request.not_found()
        path = request.httprequest.path
        if not path.endswith('/'):
            query = request.httprequest.query_string.decode()
            return request.redirect(path + '/' + ('?' + query if query else ''), code=301, local=True)
        if path not in PAGES:
            raise request.not_found()
        return render_xammer_page(path)

    @http.route(['/images/<path:subpath>', '/logo.svg', '/fevicon.png', '/favicon.svg'],
                type='http', auth='public', sitemap=False, readonly=True)
    def xammer_asset(self, subpath=None, **kwargs):
        """Serve the React ``public/`` assets at their original URLs."""
        if subpath is None:
            relative = 'theme_xammer/static/root/' + request.httprequest.path.lstrip('/')
        else:
            parts = PurePosixPath(subpath).parts
            if not parts or any(part in ('..', '.') or part.startswith('/') for part in parts):
                raise request.not_found()
            relative = 'theme_xammer/static/img/' + '/'.join(parts)
        try:
            stream = http.Stream.from_path(relative, filter_ext=_ASSET_EXTENSIONS, public=True)
        except (FileNotFoundError, ValueError):
            raise request.not_found()
        return stream.get_response(max_age=_ASSET_MAX_AGE)


class XammerHome(Website):

    @http.route()
    def index(self, **kw):
        if _is_xammer_website():
            return render_xammer_page('/')
        return super().index(**kw)
