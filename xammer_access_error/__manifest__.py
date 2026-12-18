# -*- coding: utf-8 -*-
{
    'name': 'Xammer Access Error',
    'summary': 'Professional, generic message when a user opens something they are not allowed to see',
    'description': """
Replaces the humorous Odoo access error dialog with a short, neutral message.
Access rights are unchanged. System administrators can expand the original technical
message; other users never see model names, record ids or rule names.
""",
    'version': '19.0.1.0.0',
    'category': 'Hidden',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['web'],
    'assets': {
        'web.assets_backend': [
            'xammer_access_error/static/src/access_error_dialog.js',
            'xammer_access_error/static/src/access_error_dialog.xml',
        ],
        'web.assets_tests': [
            'xammer_access_error/static/tests/access_error_tour.js',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
