# -*- coding: utf-8 -*-
{
    'name': 'Xammer Dashboard - Dashboards App Integration',
    'summary': 'Opens the right Xammer department dashboard from the existing Dashboards app icon',
    'description': """
Uses the existing Dashboards application (``spreadsheet_dashboard``, a Community module) as the
single entry point for the Xammer dashboards. No second application icon.

* Clicking the Dashboards icon asks the server where to go: the user lands on the first
  Xammer dashboard they are authorized for (Marketing users on Marketing, and so on).
* Users with no authorized Xammer dashboard land on the native Odoo dashboards, as before.
* The native dashboards stay in the app's menu ("Dashboards"), next to "Department Dashboards".
* Xammer configuration is added under the app's Configuration menu.
* Authorization is unchanged: Odoo security groups, enforced on the server by xammer_dashboard.
""",
    'version': '19.0.1.0.0',
    'category': 'Productivity',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['xammer_dashboard', 'spreadsheet_dashboard'],
    'data': ['data/landing.xml'],
    'assets': {
        'web.assets_backend': ['xammer_dashboard_home/static/src/landing.js'],
        'web.assets_tests': ['xammer_dashboard_home/static/tests/tours/*.js'],
    },
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
}
