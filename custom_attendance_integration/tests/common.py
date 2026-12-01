# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import HttpCase, TransactionCase

from ..models.dummy_data import previous_workday


ENV_PREFIXES = ('SQL_SERVER_', 'ATTENDANCE_SOURCE', 'SSL_CERT_FILE')


def isolate_environment(test_case):
    """Run a test without the deployment's SQL_SERVER_* / ATTENDANCE_SOURCE / SSL_CERT_FILE variables."""
    from unittest.mock import patch
    import os
    clean = {k: v for k, v in os.environ.items() if not k.startswith(ENV_PREFIXES)}
    patcher = patch.dict(os.environ, clean, clear=True)
    patcher.start()
    test_case.addCleanup(patcher.stop)


class AttendanceIntegrationMixin:

    @classmethod
    def _setup_integration(cls):
        cls.config = cls.env['attendance.sync.config'].create({
            'name': "Test Provider",
            'code': 'test',
            'provider_type': 'dummy_api',
            'timezone': 'UTC',
        })
        cls.bio1 = cls.env['hr.employee'].create({'name': "Bio One", 'biometric_id': 'T001', 'tz': 'UTC'})
        cls.bio2 = cls.env['hr.employee'].create({'name': "Bio Two", 'biometric_id': 'T002', 'tz': 'UTC'})
        cls.day = previous_workday(fields.Date.today())
        cls.stamp = cls.day.strftime('%Y-%m-%d')

    def _row(self, ext_id, t_in, t_out, **extra):
        row = {
            'external_employee_id': ext_id, 'employee_name': 'x',
            'attendance_date': self.stamp,
            'check_in': '%s %s' % (self.stamp, t_in) if t_in else None,
            'check_out': '%s %s' % (self.stamp, t_out) if t_out else None,
            'source': 'biometric',
        }
        row.update(extra)
        return row

    def _sync(self, rows):
        provider = self.env.registry['attendance.provider.dummy_api']
        from unittest.mock import patch
        with patch.object(provider, '_fetch_records', return_value=rows):
            return self.env['attendance.sync.service']._run_sync(self.config)

    def _make_user(self, login, groups, employee=None):
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'password': 'Test-%s-pw!' % login,
            'group_ids': [Command.link(self.env.ref('base.group_user').id)] + [
                Command.link(self.env.ref(g).id) for g in groups],
            **({'create_employee_id': employee.id} if employee else {}),
        })
        return user
