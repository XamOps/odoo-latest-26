# -*- coding: utf-8 -*-
{
    'name': 'Xammer Dashboard - Marketing',
    'summary': 'Marketing dashboard on the Xammer Dashboard framework (CRM leads, UTM sources, website traffic)',
    'description': """
Marketing data provider and a ready-made Marketing dashboard for ``xammer_dashboard``.

* Reads crm.lead, utm.source, website.visitor and website.track with the ORM, as the
  current user: access rights and record rules apply.
* Marketing Dashboard group; the dashboard is visible to that group and to Dashboard
  Administrators only.
* No external integrations (analytics, social, email platforms, automation).
""",
    'version': '19.0.1.0.0',
    'category': 'Productivity',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['xammer_dashboard', 'crm', 'utm', 'website'],
    'data': [
        'security/security.xml',
        'data/marketing_dashboard.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
