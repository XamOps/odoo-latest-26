# -*- coding: utf-8 -*-
{
    'name': 'Xammer CRM Hierarchy',
    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'Hierarchy-based lead visibility, reassignment control and ownership history',
    'description': """
Extends the standard CRM groups (Own Documents / All Documents / Administrator):
* Team Leader, Sales Manager and Head of Sales groups driven by crm.team
  (Team Leader = crm.team.user_id, Sales Manager = crm.team.sales_manager_id).
* Same-team lead visibility for every salesperson; editing stays limited to own leads.
* Owner / team changes validated in Python and logged in an ownership history.
* Customer (res.partner) salesperson changes restricted and logged.
""",
    'author': 'Xammer',
    'depends': ['crm', 'sales_team', 'mail'],
    'data': [
        'data/scopes.xml',
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/permission_defaults.xml',
        'views/crm_team_views.xml',
        'views/history_views.xml',
        'views/permission_views.xml',
        'wizard/crm_lead_transfer_wizard_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
