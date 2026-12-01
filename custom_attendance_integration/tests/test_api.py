# -*- coding: utf-8 -*-
import json

from odoo.tests import tagged
from odoo.tests.common import HttpCase

from .common import AttendanceIntegrationMixin

FEED_URL = '/custom_attendance/api/v1/dummy/attendance'
MY_URL = '/custom_attendance/api/v1/attendances'


@tagged('post_install', '-at_install')
class TestAttendanceApi(AttendanceIntegrationMixin, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_integration()
        cls.emp_user = cls._make_user(cls, 'api_employee', [], employee=cls.bio1)
        cls.hr_user = cls._make_user(cls, 'api_hr', ['hr_attendance.group_hr_attendance_user'])
        for emp in (cls.bio1, cls.bio2):
            cls.env['hr.attendance'].create({
                'employee_id': emp.id,
                'check_in': '%s 09:00:00' % cls.stamp, 'check_out': '%s 18:00:00' % cls.stamp})

    def _get(self, url, token=None):
        headers = {'Authorization': 'Bearer %s' % token} if token else {}
        return self.url_open(url, headers=headers)

    def test_dummy_feed_requires_token(self):
        self.assertEqual(self._get(FEED_URL).status_code, 401)
        self.assertEqual(self._get(FEED_URL, 'wrong-token').status_code, 401)
        self.assertEqual(self._get(FEED_URL, 'x' * 5).status_code, 401)

    def test_dummy_feed_returns_valid_data(self):
        response = self._get(FEED_URL + '?date_from=%s&date_to=%s' % (self.stamp, self.stamp), self.config.api_token)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        row = payload['data'][0]
        self.assertEqual(
            set(row), {'external_employee_id', 'employee_name', 'attendance_date', 'check_in', 'check_out', 'source'})
        self.assertEqual(row['source'], 'biometric')

    def test_dummy_feed_rejects_bad_range(self):
        response = self._get(FEED_URL + '?date_from=2026-02-01&date_to=2026-01-01', self.config.api_token)
        self.assertEqual(response.status_code, 400)
        response = self._get(FEED_URL + '?date_from=garbage', self.config.api_token)
        self.assertEqual(response.status_code, 400)

    def test_dummy_feed_rejects_inactive_config_token(self):
        token = self.config.api_token
        self.config.active = False
        self.assertEqual(self._get(FEED_URL, token).status_code, 401)

    def test_my_attendances_requires_login(self):
        response = self.url_open(MY_URL, allow_redirects=False)
        self.assertIn(response.status_code, (303, 401, 403))
        self.assertNotIn('"success"', response.text)

    def test_employee_cannot_read_others_by_parameter(self):
        self.authenticate('api_employee', 'Test-api_employee-pw!')
        response = self.url_open('%s?date_from=%s&date_to=%s&employee_id=%s' % (
            MY_URL, self.stamp, self.stamp, self.bio2.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], [])
        response = self.url_open('%s?date_from=%s&date_to=%s' % (MY_URL, self.stamp, self.stamp))
        self.assertEqual([r['employee_id'] for r in response.json()['data']], [self.bio1.id])

    def test_hr_user_sees_all(self):
        self.authenticate('api_hr', 'Test-api_hr-pw!')
        response = self.url_open('%s?date_from=%s&date_to=%s' % (MY_URL, self.stamp, self.stamp))
        self.assertEqual({r['employee_id'] for r in response.json()['data']}, {self.bio1.id, self.bio2.id})
