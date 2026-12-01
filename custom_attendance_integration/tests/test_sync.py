# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.dummy_data import build_dummy_feed
from .common import AttendanceIntegrationMixin
from odoo import fields
from datetime import timedelta


@tagged('post_install', '-at_install')
class TestAttendanceSync(AttendanceIntegrationMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_integration()

    def _attendances(self, employee):
        return self.env['hr.attendance'].search([('employee_id', '=', employee.id)])

    def test_dummy_feed_scenarios(self):
        today = fields.Date.today()
        rows = build_dummy_feed(today - timedelta(days=14), today, today, include_invalid=False)
        self.assertTrue(rows)
        self.assertTrue(all(r['source'] == 'biometric' for r in rows))
        self.assertTrue(any(r['check_out'] is None for r in rows), "incomplete rows expected")
        self.assertTrue(any(r['check_in'].endswith('09:45:00') for r in rows), "late arrivals expected")
        self.assertTrue(any((r['check_out'] or '').endswith('16:30:00') for r in rows), "early departures expected")

    def test_create_and_duplicates(self):
        rows = [self._row('T001', '09:15:00', '18:10:00'), self._row('T002', '09:30:00', '18:00:00')]
        log = self._sync(rows)
        self.assertEqual((log.state, log.created_count, log.failed_count), ('success', 2, 0))
        att = self._attendances(self.bio1)
        self.assertEqual(att.attendance_source, 'biometric')
        self.assertEqual(att.check_in.strftime('%H:%M'), '09:15')
        log2 = self._sync(rows)
        self.assertEqual((log2.created_count, log2.skipped_count), (0, 2))
        self.assertEqual(len(self._attendances(self.bio1)), 1)

    def test_duplicate_row_in_same_feed(self):
        row = self._row('T001', '09:00:00', '18:00:00')
        log = self._sync([row, dict(row)])
        self.assertEqual((log.created_count, log.skipped_count), (1, 1))

    def test_unknown_employee_and_invalid_data(self):
        log = self._sync([
            self._row('NOPE', '09:00:00', '18:00:00'),
            self._row('T001', None, None, check_in='garbage'),
            self._row('T001', '18:00:00', '09:00:00'),          # check-out before check-in
            self._row('', '09:00:00', '18:00:00'),
            self._row('T001', '09:00:00', '18:00:00', source='fax'),
            'not-a-dict',
            self._row('T002', '09:00:00', '18:00:00'),          # the only valid row
        ])
        self.assertEqual(log.state, 'partial')
        self.assertEqual((log.received_count, log.created_count, log.failed_count), (7, 1, 6))
        kinds = log.line_ids.mapped('kind')
        self.assertEqual(kinds.count('unmapped'), 1)
        self.assertEqual(kinds.count('invalid'), 5)
        self.assertFalse(self._attendances(self.bio1))

    def test_archived_employee_is_rejected(self):
        self.bio2.active = False
        log = self._sync([self._row('T002', '09:00:00', '18:00:00')])
        self.assertEqual((log.state, log.failed_count), ('failed', 1))
        self.assertIn('archived', log.line_ids.message)

    def test_incomplete_then_completed(self):
        log = self._sync([self._row('T001', '09:00:00', None)])
        self.assertEqual(log.created_count, 1)
        att = self._attendances(self.bio1)
        self.assertFalse(att.check_out)
        self.assertEqual(att.attendance_status, 'incomplete')
        log = self._sync([self._row('T001', '09:00:00', '18:00:00')])
        self.assertEqual((log.created_count, log.updated_count), (0, 1))
        self.assertEqual(len(self._attendances(self.bio1)), 1)
        self.assertEqual(att.check_out.strftime('%H:%M'), '18:00')
        self.assertEqual(att.out_mode, 'technical')

    def test_manual_corrections_are_never_overwritten(self):
        self._sync([self._row('T001', '09:00:00', '18:00:00')])
        att = self._attendances(self.bio1)
        att.write({'check_out': att.check_in + timedelta(hours=5)})
        log = self._sync([self._row('T001', '09:00:00', '18:00:00')])
        self.assertEqual((log.updated_count, log.skipped_count), (0, 1))
        self.assertEqual(att.check_out, att.check_in + timedelta(hours=5))

    def test_existing_manual_record_same_check_in_is_skipped(self):
        self.env['hr.attendance'].create({
            'employee_id': self.bio1.id,
            'check_in': '%s 09:00:00' % self.stamp, 'check_out': '%s 12:00:00' % self.stamp})
        log = self._sync([self._row('T001', '09:00:00', '18:00:00')])
        self.assertEqual((log.created_count, log.skipped_count, log.failed_count), (0, 1, 0))

    def test_overlapping_record_is_reported_not_raised(self):
        self.env['hr.attendance'].create({
            'employee_id': self.bio1.id,
            'check_in': '%s 08:00:00' % self.stamp, 'check_out': '%s 12:00:00' % self.stamp})
        log = self._sync([self._row('T001', '09:00:00', '18:00:00'), self._row('T002', '09:00:00', '18:00:00')])
        self.assertEqual((log.state, log.created_count, log.failed_count), ('partial', 1, 1))
        self.assertEqual(log.line_ids.kind, 'error')

    def test_timezone_conversion(self):
        self.config.timezone = 'Asia/Kolkata'
        self._sync([self._row('T001', '09:00:00', '18:00:00')])
        att = self._attendances(self.bio1)
        self.assertEqual(att.check_in.strftime('%H:%M'), '03:30')   # stored in UTC

    def test_status_computation(self):
        self.bio1.company_id.write({'attendance_shift_start': 9.0, 'attendance_shift_end': 18.0, 'attendance_late_grace': 15})
        self._sync([self._row('T001', '09:45:00', '16:30:00')])
        self.assertEqual(self._attendances(self.bio1).attendance_status, 'late_early')
        self._sync([self._row('T002', '09:10:00', '18:00:00')])
        self.assertEqual(self._attendances(self.bio2).attendance_status, 'on_time')

    def test_provider_failure_is_logged(self):
        provider = self.env.registry['attendance.provider.dummy_api']
        with patch.object(provider, '_fetch_records', side_effect=UserError("boom")):
            log = self.env['attendance.sync.service']._run_sync(self.config)
        self.assertEqual(log.state, 'failed')
        self.assertIn('boom', log.message)
        self.assertEqual(self.config.last_sync_state, 'failed')

    def test_dummy_provider_http_client(self):
        """The provider parses the API envelope and sends the bearer token."""
        response = MagicMock()
        response.json.return_value = {'success': True, 'data': [self._row('T001', '09:00:00', '18:00:00')]}
        with patch('requests.get', return_value=response) as mocked:
            data = self.env['attendance.provider.dummy_api']._fetch_records(
                self.config, self.day, self.day)
        self.assertEqual(len(data), 1)
        self.assertEqual(
            mocked.call_args.kwargs['headers']['Authorization'], 'Bearer %s' % self.config.api_token)
        response.json.return_value = {'success': False}
        with patch('requests.get', return_value=response), self.assertRaises(UserError):
            self.env['attendance.provider.dummy_api']._fetch_records(self.config, self.day, self.day)

    def test_seed_is_idempotent(self):
        seed = self.env['attendance.dummy.seed']
        seed._run()
        counts = (self.env['hr.employee'].search_count([('biometric_id', 'like', 'BIO%')]),
                  self.env['hr.attendance'].search_count([]))
        seed._run()
        self.assertEqual(counts, (self.env['hr.employee'].search_count([('biometric_id', 'like', 'BIO%')]),
                                  self.env['hr.attendance'].search_count([])))
        self.assertEqual(counts[0], 6)
