# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import AttendanceIntegrationMixin


@tagged('post_install', '-at_install')
class TestAttendanceSecurity(AttendanceIntegrationMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_integration()
        cls.admin_user = cls._make_user(cls, 'sec_admin', ['hr_attendance.group_hr_attendance_manager'])
        cls.hr_manager = cls._make_user(
            cls, 'sec_hr_manager', ['hr_attendance.group_hr_attendance_user', 'hr.group_hr_manager'])
        cls.officer = cls._make_user(cls, 'sec_officer', ['hr_attendance.group_hr_attendance_officer'])
        cls.emp_user = cls._make_user(cls, 'sec_employee', [], employee=cls.bio1)
        cls.bio2.attendance_manager_id = cls.officer
        provider = cls.env.registry['attendance.provider.dummy_api']
        from unittest.mock import patch
        rows = [cls._row(cls, 'T001', '09:00:00', '18:00:00'), cls._row(cls, 'T002', '09:00:00', '18:00:00')]
        with patch.object(provider, '_fetch_records', return_value=rows):
            cls.env['attendance.sync.service']._run_sync(cls.config)
        Attendance = cls.env['hr.attendance']
        cls.att1 = Attendance.search([('employee_id', '=', cls.bio1.id)])
        cls.att2 = Attendance.search([('employee_id', '=', cls.bio2.id)])

    def _visible(self, user):
        return self.env['hr.attendance'].with_user(user).search(
            [('id', 'in', (self.att1 | self.att2).ids)])

    def test_employee_sees_only_own(self):
        self.assertEqual(self._visible(self.emp_user), self.att1)
        with self.assertRaises(AccessError):
            self.att2.with_user(self.emp_user).read(['check_in'])

    def test_employee_cannot_modify_biometric(self):
        att = self.att1.with_user(self.emp_user)
        with self.assertRaises(AccessError):
            att.write({'check_out': fields.Datetime.now()})
        with self.assertRaises(AccessError):
            att.unlink()
        with self.assertRaises(AccessError):
            self.env['hr.attendance'].with_user(self.emp_user).create({
                'employee_id': self.bio1.id, 'check_in': '2020-01-01 09:00:00'})

    def test_employee_cannot_access_integration(self):
        for model in ('attendance.sync.config', 'attendance.sync.log', 'attendance.sync.log.line'):
            with self.assertRaises(AccessError, msg=model):
                self.env[model].with_user(self.emp_user).search([])

    def test_hr_manager_sees_all_and_corrects(self):
        self.assertEqual(self._visible(self.hr_manager), self.att1 | self.att2)
        self.att1.with_user(self.hr_manager).write({'check_out': self.att1.check_in + timedelta(hours=4)})
        # but cannot touch integration settings; logs are read-only
        with self.assertRaises(AccessError):
            self.env['attendance.sync.config'].with_user(self.hr_manager).search([])
        log = self.env['attendance.sync.log'].with_user(self.hr_manager).search([])
        self.assertTrue(log)
        with self.assertRaises(AccessError):
            log.write({'message': 'x'})
        with self.assertRaises(AccessError):
            self.config.with_user(self.hr_manager).action_sync_now()

    def test_officer_limited_to_managed_employees(self):
        self.assertEqual(self._visible(self.officer), self.att2)
        with self.assertRaises(AccessError):
            self.env['attendance.sync.config'].with_user(self.officer).search([])
        # an officer may not correct biometric records, even for managed employees
        with self.assertRaises(AccessError):
            self.att2.with_user(self.officer).write({'check_out': self.att2.check_in + timedelta(hours=3)})

    def test_admin_full_access_and_sync(self):
        self.assertEqual(self._visible(self.admin_user), self.att1 | self.att2)
        config = self.config.with_user(self.admin_user)
        self.assertTrue(config.api_token)
        provider = self.env.registry['attendance.provider.dummy_api']
        from unittest.mock import patch
        with patch.object(provider, '_fetch_records', return_value=[]):
            action = config.action_sync_now()
        self.assertEqual(action['res_model'], 'attendance.sync.log')

    def test_nobody_can_forge_source_fields(self):
        for user in (self.admin_user, self.hr_manager):
            with self.assertRaises(AccessError):
                self.att1.with_user(user).write({'attendance_source': 'manual'})
            with self.assertRaises(AccessError):
                self.env['hr.attendance'].with_user(user).create({
                    'employee_id': self.bio1.id, 'check_in': '2020-01-01 09:00:00',
                    'attendance_source': 'biometric'})

    def test_service_methods_are_not_rpc_callable(self):
        service = self.env['attendance.sync.service']
        self.assertTrue(all(n.startswith('_') for n in ('_run_sync', '_process', '_finish')))
        self.assertFalse(hasattr(service, 'run_sync'))
