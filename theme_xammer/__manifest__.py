{
    'name': 'Xammer Theme',
    'summary': 'xammer.com look and feel: dark/light design tokens, Inter, header, footer, animations',
    'description': """
Website theme reproducing the React xammer.com design on Odoo 19 Community:
design tokens and component styles ported from the React stylesheets,
self-hosted Inter, the Xammer header (Cloud and Products dropdowns, mobile
drawer, dark/light toggle without flash), footer, WhatsApp button, 404 page
and the scroll/counter/FAQ/testimonial/hero-canvas interactions.

Page content and routing live in ``xammer_website_core``.
""",
    'version': '19.0.1.0.0',
    'category': 'Theme/Corporate',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['website'],
    'data': [
        'views/xm_chrome.xml',
        'views/layout.xml',
    ],
    'assets': {
        'web._assets_primary_variables': [
            ('before', 'website/static/src/scss/primary_variables.scss',
             'theme_xammer/static/src/scss/primary_variables.scss'),
        ],
        'web.assets_frontend': [
            'theme_xammer/static/src/css/*.css',
            'theme_xammer/static/src/js/*.js',
        ],
    },
}
