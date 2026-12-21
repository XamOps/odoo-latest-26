# -*- coding: utf-8 -*-
{
    'name': 'Xammer Branding',
    'summary': 'Xammer favicon for the backend and login page (replaces the Odoo icon in the browser tab)',
    'description': """
Replaces the default Odoo favicon served by ``web.layout`` with the Xammer icon.
Pages that set their own icon (website pages use the favicon of the Website settings) keep it.
""",
    'version': '19.0.1.0.0',
    'category': 'Hidden',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['web'],
    'data': ['views/webclient_templates.xml'],
    'installable': True,
    'application': False,
    'auto_install': False,
}
