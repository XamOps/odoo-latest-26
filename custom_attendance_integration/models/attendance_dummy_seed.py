# -*- coding: utf-8 -*-
"""Idempotent local seeding. Safe to run repeatedly; never deletes anything.

Shell usage (from odoo19/)::

    python odoo-bin shell -c config/odoo.conf -d pixel_local --no-http <<'EOF'
    print(env['attendance.dummy.seed']._run(create_users=True, sync=True))
    env.cr.commit()
    EOF
"""
import logging
import secrets
from datetime import datetime, timedelta

from odoo import Command, fields, models

from .dummy_data import DUMMY_EMPLOYEES, previous_workday
from .tools import local_to_utc_naive

_logger = logging.getLogger(__name__)

CONFIG_CODE = 'dummy'

# login, display name, extra groups, employee biometric id to link (or None)
ROLE_USERS = [
    ('att_admin@example.test', "Attendance Administrator (test)",
     ['hr_attendance.group_hr_attendance_manager'], None),
    ('hr_manager@example.test', "HR Manager (test)",
     ['hr_attendance.group_hr_attendance_user', 'hr.group_hr_manager'], None),
    ('hr_officer@example.test', "HR Officer (test)",
     ['hr_attendance.group_hr_attendance_officer'], None),
    ('employee@example.test', "Rahul Sharma",
     [], 'BIO001'),
]
# Employees whose attendance the test HR officer manages (Officer rule is per-employee)
OFFICER_MANAGED = ('BIO003', 'BIO004')


class AttendanceDummySeed(models.AbstractModel):
    _name = 'attendance.dummy.seed'
    _description = "Attendance Dummy Data Seeding"

    def _run(self, config=None, create_users=False, sync=False):
        """Create (or reuse) the dummy provider, employees and sample manual attendances.

        :returns: dict with created test-user credentials (only for newly created users).
        """
        config = (config or self._ensure_config()).sudo()
        employees = self._ensure_employees(config)
        self._ensure_manual_attendances(config, employees)
        credentials = self._ensure_users(employees) if create_users else {}
        if sync:
            self.env['attendance.sync.service']._run_sync(config, trigger='manual')
        return credentials

    def _ensure_config(self):
        Config = self.env['attendance.sync.config'].sudo().with_context(active_test=False)
        config = Config.search([('code', '=', CONFIG_CODE)], limit=1)
        if not config:
            config = Config.create({
                'name': "Dummy Biometric API",
                'code': CONFIG_CODE,
                'provider_type': 'dummy_api',
            })
        return config

    def _ensure_employees(self, config):
        Employee = self.env['hr.employee'].sudo().with_context(active_test=False)
        result = {}
        for bio_id, name in DUMMY_EMPLOYEES:
            employee = Employee.search([('biometric_id', '=', bio_id)], limit=1)
            if not employee:
                # reuse an existing employee with the same name that is not mapped yet
                employee = Employee.search([('name', '=', name), ('biometric_id', '=', False),
                                            ('company_id', '=', config.company_id.id)], limit=1)
                if employee:
                    employee.biometric_id = bio_id
            if not employee:
                employee = Employee.create({
                    'name': name,
                    'biometric_id': bio_id,
                    'tz': config.timezone,
                    'company_id': config.company_id.id,
                })
            result[bio_id] = employee
        return result

    def _ensure_manual_attendances(self, config, employees):
        """Manual (non-biometric) records on an older day, outside the biometric window."""
        day = previous_workday(fields.Date.today() - timedelta(days=config.lookback_days + 2))
        Attendance = self.env['hr.attendance'].sudo().with_context(tracking_disable=True)
        for bio_id, t_in, t_out in (('BIO001', '09:10:00', '17:40:00'), ('BIO002', '09:30:00', '18:15:00')):
            employee = employees[bio_id]
            check_in = local_to_utc_naive(
                datetime.strptime('%s %s' % (day, t_in), '%Y-%m-%d %H:%M:%S'), config.timezone)
            check_out = local_to_utc_naive(
                datetime.strptime('%s %s' % (day, t_out), '%Y-%m-%d %H:%M:%S'), config.timezone)
            if not Attendance.search_count([('employee_id', '=', employee.id), ('check_in', '=', check_in)]):
                Attendance.create({'employee_id': employee.id, 'check_in': check_in, 'check_out': check_out})

    def _ensure_users(self, employees):
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        credentials = {}
        base_group = self.env.ref('base.group_user')
        users = {}
        for login, name, group_xmlids, bio_id in ROLE_USERS:
            user = Users.search([('login', '=', login)], limit=1)
            if not user:
                password = secrets.token_urlsafe(9)
                vals = {
                    'name': name,
                    'login': login,
                    'password': password,
                    'group_ids': [Command.link(base_group.id)] + [
                        Command.link(self.env.ref(xmlid).id) for xmlid in group_xmlids],
                }
                if bio_id:
                    vals['create_employee_id'] = employees[bio_id].id
                user = Users.create(vals)
                credentials[login] = password
            users[login] = user
        officer = users['hr_officer@example.test']
        for bio_id in OFFICER_MANAGED:
            employees[bio_id].attendance_manager_id = officer
        return credentials
