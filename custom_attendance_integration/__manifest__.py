# -*- coding: utf-8 -*-
{
    'name': 'Attendance Integration',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Attendances',
    'summary': 'Synchronize attendance from an external biometric system (dummy API provider included)',
    'description': """
Synchronizes attendance records from an external biometric system into
hr.attendance using a pluggable provider architecture.

* Provider interface (dummy HTTP API included, real database provider later)
* Validation, employee mapping (Biometric ID) and idempotent synchronization
* Synchronization logs, attendance source and status in the Attendance app
* Reuses the standard Attendance security groups and record rules
""",
    'author': 'Pixelwave Infotech',
    'website': 'https://pixelwaveinfotech.com',
    'depends': ['hr_attendance'],
    'external_dependencies': {'python': ['requests']},
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'views/attendance_sync_config_views.xml',
        'views/attendance_sync_log_views.xml',
        'views/hr_attendance_views.xml',
        'views/hr_employee_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
