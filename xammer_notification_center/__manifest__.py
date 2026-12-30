# -*- coding: utf-8 -*-
{
    'name': 'Xammer Notification Center',
    'version': '19.0.1.0.0',
    'category': 'Productivity/Discuss',
    'summary': 'Real-time notification bell, desktop and Web Push notifications for business events',
    'description': """
Builds on Odoo's own bus, Discuss, Inbox and Web Push (mail.push.device / VAPID / service worker):
* Notification bell in the systray with unread counter, history, mark read, clear and open record.
* Business events: CRM, Sales, Activities (assigned, due, overdue), mentions, Calendar, Administration.
* Desktop notifications when Odoo is not in focus, Web Push when it is closed.
* Personal preferences: categories, minimum priority, sound, desktop, push, quiet and working hours.
  Do Not Disturb is Odoo's own "Do Not Disturb" status.
Discuss messages, Inbox notifications and calls keep using Odoo's own notifications.
""",
    'author': 'Xammer',
    'depends': ['mail', 'bus', 'crm', 'sale', 'calendar'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/cron.xml',
        'views/notification_views.xml',
        'views/res_users_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'xammer_notification_center/static/src/**/*',
        ],
        'web.assets_tests': [
            'xammer_notification_center/static/tests/tours/**/*',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
