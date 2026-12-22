# -*- coding: utf-8 -*-
{
    'name': 'Xammer Dashboard - Marketing',
    'summary': 'Marketing dashboard on the Xammer Dashboard framework (CRM leads, UTM sources, website traffic)',
    'description': """
Marketing data provider and a ready-made Marketing dashboard for ``xammer_dashboard``.

* Reads crm.lead, utm.source, website.visitor and website.track with the ORM, as the
  current user: access rights and record rules apply.
* Marketing leads only: a lead counts when its UTM medium is flagged as a Marketing source
  (CRM > Configuration > Marketing Sources). Website and Website Chatbot are flagged by default;
  leads created by hand get the non-Marketing medium "Manual Entry" unless the user picks a
  Marketing one.
* Lead tracking: Marketing source, CRM stage, owner and next activity, with filters and actions.
* Marketing Dashboard group; the dashboard is visible to that group and to Dashboard
  Administrators only.
* No external integrations (analytics, social, email platforms, automation).
""",
    'version': '19.0.1.1.0',
    'category': 'Productivity',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['xammer_dashboard', 'crm', 'utm', 'website'],
    'data': [
        'security/security.xml',
        'data/utm_data.xml',
        'data/marketing_dashboard.xml',
        'views/utm_medium_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'assets': {
        'web.assets_tests': ['xammer_dashboard_marketing/static/tests/tours/*.js'],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
