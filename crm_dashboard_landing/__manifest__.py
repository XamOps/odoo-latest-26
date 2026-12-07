# -*- coding: utf-8 -*-
{
    'name': 'CRM Dashboard Integration',
    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'Keep the standard CRM landing page with the Cybrosys Dashboard as a CRM menu; '
               'make its charts respect record rules',
    'description': """
Compatibility layer for the vendor module crm_dashboard (Cybrosys), which is not modified.

* The CRM application icon keeps opening the standard CRM page (Sales > My Pipeline).
  The vendor's "Dashboard" menu stays the first item of the CRM menu bar.
* Dashboard methods that read crm.lead with raw SQL are re-implemented with the ORM,
  so record rules and allowed companies apply (a salesperson only sees figures from
  leads they can access).
* Professional dashboard (sidebar, header, KPI cards, charts, tables) for the existing
  dashboard action (tag crm_dashboard), fed by crm.lead.get_crm_pro_dashboard (ORM only).
* Chart.js is loaded from Odoo's bundled copy instead of an external CDN.
""",
    'author': 'Pixelwave Infotech',
    'website': 'https://pixelwaveinfotech.com',
    'depends': ['crm_dashboard'],
    'data': ['data/crm_menu.xml'],
    'assets': {
        'web.assets_backend': [
            # The vendor's dashboard screen is replaced by the professional layout below.
            # Its files stay untouched on disk; they are only left out of the bundle
            # (its CSS also contained global h2/canvas rules affecting every backend page).
            ('remove', 'https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js'),
            ('remove', 'crm_dashboard/static/src/css/style.css'),
            ('remove', 'crm_dashboard/static/src/js/crm_dashboard.js'),
            ('remove', 'crm_dashboard/static/src/xml/dashboard_templates.xml'),
            'crm_dashboard_landing/static/src/dashboard/**/*',
        ],
        'web.assets_unit_tests': [
            'crm_dashboard_landing/static/tests/**/*.test.js',
        ],
    },
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'auto_install': False,
    'application': False,
    'license': 'LGPL-3',
}
