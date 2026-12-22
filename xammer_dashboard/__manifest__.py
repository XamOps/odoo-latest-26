# -*- coding: utf-8 -*-
{
    'name': 'Xammer Dashboard',
    'summary': 'Reusable, configurable dashboard framework (dashboards, sections, widgets)',
    'description': """
Foundation for company-wide dashboards on Odoo 19 Community.

* Dashboards, sections and widgets (KPI card, chart, data table) configured from backend views.
* Group-based visibility enforced by access rights and record rules, not by the UI.
* Pluggable data providers: other modules add a provider model without changing this addon.
* OWL client: sidebar navigation, header, date filter, KPI cards, charts (Odoo's bundled
  Chart.js), data tables, and empty/loading/error states.
* Ships no dashboard data and no department integrations: dashboards come from addons that
  provide a data provider. Development fixtures live in the optional ``xammer_dashboard_dev``.
""",
    'version': '19.0.1.0.0',
    'category': 'Productivity',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['web'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/dashboard_views.xml',
        'views/section_views.xml',
        'views/widget_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'xammer_dashboard/static/src/scss/dashboard.scss',
            'xammer_dashboard/static/src/core/**/*',
            'xammer_dashboard/static/src/components/**/*',
        ],
        'web.assets_tests': [
            'xammer_dashboard/static/tests/tours/*.js',
        ],
        'web.assets_unit_tests': [
            'xammer_dashboard/static/tests/**/*.test.js',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}
