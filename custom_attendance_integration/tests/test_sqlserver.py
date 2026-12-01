# -*- coding: utf-8 -*-
"""SQL Server provider tests. The connection is mocked: no pyodbc, no network.

The sample rows are the real attendanceLogs rows (employee 2564, 11-30 Oct 2026).
"""
import os
import sys
from collections import namedtuple
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import isolate_environment

from ..models.attendance_provider_sqlserver import COLUMNS

Row = namedtuple('Row', COLUMNS)
NONE = '1900-01-01 00:00:00'
D1, D2 = 'Device 1', 'Device 2'

# (id, date, in, in device, out, out device)
SAMPLE = [
    (2959, '2026-10-11', NONE, None, NONE, None),                                      # weekly off
    (2960, '2026-10-12', '2026-10-12 10:28:24', D1, '2026-10-12 18:58:44', D1),
    (2961, '2026-10-13', '2026-10-13 10:31:30', D1, '2026-10-13 19:38:30', D1),
    (2962, '2026-10-14', '2026-10-14 10:42:30', D1, '2026-10-14 20:22:23', D1),
    (2963, '2026-10-15', '2026-10-14 20:33:14', D1, '2026-10-15 18:11:05', D1),        # in on previous day
    (2964, '2026-10-16', '2026-10-16 10:52:52', D1, '2026-10-16 18:04:35', D1),
    (2965, '2026-10-17', NONE, None, NONE, None),                                      # absent
    (2966, '2026-10-18', NONE, None, NONE, None),                                      # weekly off
    (2967, '2026-10-19', '2026-10-19 10:34:16', D1, '2026-10-19 18:20:54', D1),
    (2968, '2026-10-20', NONE, None, NONE, None),                                      # absent
    (2969, '2026-10-21', '2026-10-21 10:42:02', D1, '2026-10-21 18:49:18', D1),
    (2970, '2026-10-22', '2026-10-22 10:41:37', D1, '2026-10-22 17:20:45', D1),
    (2971, '2026-10-23', '2026-10-23 10:39:29', D1, '2026-10-23 18:59:49', D1),
    (2972, '2026-10-24', NONE, None, NONE, None),                                      # absent
    (2973, '2026-10-25', NONE, None, NONE, None),                                      # weekly off
    (2974, '2026-10-26', '2026-10-26 10:34:17', D1, '2026-10-26 19:32:55', D2),
    (2975, '2026-10-27', '2026-10-27 10:50:38', D1, '2026-10-27 19:21:09', D2),
    (2976, '2026-10-28', '2026-10-28 10:33:53', D1, '2026-10-28 20:08:23', D1),
    (2977, '2026-10-29', '2026-10-29 10:29:39', D1, '2026-10-29 20:07:12', D1),
    (2978, '2026-10-30', '2026-10-30 10:51:50', D1, '2026-10-30 18:30:00', 'SE'),
]
WORKING = 14      # rows with a punch
REJECTED = 1      # 2963
IGNORED = 6       # weekly off / absent


def sample_rows(rows=SAMPLE):
    return [Row(i, datetime.strptime(d, '%Y-%m-%d'), 2564, tin, din, tout, dout)
            for i, d, tin, din, tout, dout in rows]


class FakeCursor:
    def __init__(self, rows):
        self.rows, self.calls, self.closed = rows, [], False

    def execute(self, sql, *params):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rows):
        self._cursor, self.closed = FakeCursor(rows), False

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True


@tagged('post_install', '-at_install')
class TestSqlServerProvider(TransactionCase):

    def setUp(self):
        super().setUp()
        isolate_environment(self)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.env['attendance.sync.config'].create({
            'name': "Biometric SQL Server", 'code': 'sqltest', 'provider_type': 'sqlserver',
            'timezone': 'UTC', 'lookback_days': 60,
            'sql_host': '10.0.1.25', 'sql_database': 'Biometric', 'sql_username': 'odoo_ro',
        })
        cls.employee = cls.env['hr.employee'].create({'name': "Employee 2564", 'biometric_id': '2564', 'tz': 'UTC'})
        cls.provider_cls = cls.env.registry['attendance.provider.sqlserver']

    def _sync(self, rows=None, connection=None):
        connection = connection or FakeConnection(sample_rows() if rows is None else rows)
        with patch.object(self.provider_cls, '_connect', return_value=connection):
            log = self.env['attendance.sync.service']._run_sync(self.config)
        return log, connection

    def _attendances(self):
        return self.env['hr.attendance'].search([('employee_id', '=', self.employee.id)])

    # -- reading and interpreting the real data ---------------------------------

    def test_fetch_interprets_real_rows(self):
        conn = FakeConnection(sample_rows())
        with patch.object(self.provider_cls, '_connect', return_value=conn):
            rows, watermark, ignored = self.env['attendance.provider.sqlserver']._fetch_batch(
                self.config, datetime(2026, 9, 1).date(), datetime(2026, 11, 1).date())
        self.assertEqual((len(rows), ignored, watermark), (WORKING, IGNORED, 2978))
        self.assertTrue(conn.closed and conn._cursor.closed, "cursor and connection must always be closed")
        first = rows[0]
        self.assertEqual(first['external_employee_id'], '2564')
        self.assertEqual((first['check_in'], first['check_out']), ('2026-10-12 10:28:24', '2026-10-12 18:58:44'))
        self.assertEqual(first['source'], 'biometric')
        self.assertEqual(rows[-1]['out_device'], 'SE')

    def test_query_is_parameterized_read_only_and_incremental(self):
        conn = FakeConnection([])
        with patch.object(self.provider_cls, '_connect', return_value=conn):
            self.env['attendance.provider.sqlserver']._fetch_batch(
                self.config, datetime(2026, 9, 1).date(), datetime(2026, 11, 1).date())
        sql, params = conn._cursor.calls[0]
        self.assertTrue(sql.startswith('SELECT TOP (5000)'))
        self.assertNotRegex(sql.upper(), r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|EXEC|MERGE)\b')
        self.assertIn('[AttendanceDate] < ?', sql)
        self.assertIn('[AttendanceDate] >= ?', sql)       # first run: bounded by the lookback date
        self.assertNotIn('AttendanceLogId] >', sql)
        self.assertEqual(params[1], datetime(2026, 9, 1))
        self.config.last_source_id = 2978
        conn = FakeConnection([])
        with patch.object(self.provider_cls, '_connect', return_value=conn):
            self.env['attendance.provider.sqlserver']._fetch_batch(
                self.config, datetime(2026, 9, 1).date(), datetime(2026, 11, 1).date())
        sql, params = conn._cursor.calls[0]
        self.assertIn('[AttendanceLogId] > ?', sql)
        self.assertNotIn('[AttendanceDate] >=', sql)      # later runs: watermark only
        self.assertEqual(params[1], 2978)

    # -- end to end through the existing pipeline --------------------------------

    def test_sync_creates_attendances_and_logs_rejected_row(self):
        log, _conn = self._sync()
        self.assertEqual(
            (log.state, log.received_count, log.created_count, log.failed_count, log.skipped_count),
            ('partial', WORKING, WORKING - REJECTED, REJECTED, IGNORED))
        self.assertEqual(log.line_ids.external_employee_id, '2564')
        self.assertIn('not on the attendance date', log.line_ids.message)
        self.assertIn('2026-10-14 20:33:14', log.line_ids.payload)
        attendances = self._attendances()
        self.assertEqual(len(attendances), WORKING - REJECTED)
        self.assertEqual(set(attendances.mapped('attendance_source')), {'biometric'})
        oct12 = attendances.filtered(lambda a: a.check_in.strftime('%Y-%m-%d') == '2026-10-12')
        self.assertEqual(oct12.check_out.strftime('%H:%M:%S'), '18:58:44')
        self.assertEqual(self.config.last_source_id, 2978)

    def test_mismatch_rows_import_when_check_is_disabled(self):
        self.config.enforce_attendance_date = False
        log, _conn = self._sync()
        self.assertEqual((log.created_count, log.failed_count), (WORKING, 0))

    def test_incremental_run_and_no_duplicates(self):
        self._sync()
        count = len(self._attendances())
        log, conn = self._sync(rows=[])                       # watermark: nothing newer
        self.assertEqual((log.state, log.received_count, log.created_count), ('success', 0, 0))
        self.assertEqual(conn._cursor.calls[0][1][1], 2978)
        self.config.action_reset_watermark()                  # force a full re-read
        log, _conn = self._sync()
        self.assertEqual(log.created_count, 0)
        self.assertEqual(log.skipped_count, WORKING - REJECTED + IGNORED)
        self.assertEqual(len(self._attendances()), count)

    def test_new_day_is_picked_up_incrementally(self):
        self._sync(rows=sample_rows(SAMPLE[:10]))
        self.assertEqual(self.config.last_source_id, 2968)
        log, conn = self._sync(rows=sample_rows(SAMPLE[10:]))
        self.assertEqual(conn._cursor.calls[0][1][1], 2968)
        self.assertEqual(log.created_count, 8)        # rows 2969-2978: 8 working days

    def test_unmapped_employee_is_logged_without_stopping(self):
        rows = sample_rows(SAMPLE[1:3]) + [Row(3000, datetime(2026, 10, 30), 9999,
                                               '2026-10-30 10:00:00', D1, '2026-10-30 18:00:00', D1)]
        log, _conn = self._sync(rows=rows)
        self.assertEqual((log.state, log.created_count, log.failed_count), ('partial', 2, 1))
        self.assertEqual(log.line_ids.kind, 'unmapped')
        self.assertEqual(log.line_ids.external_employee_id, '9999')
        self.assertEqual(self.config.last_source_id, 3000)

    def test_watermark_not_advanced_when_every_row_is_rejected(self):
        self.employee.biometric_id = False                   # mapping not done yet
        log, _conn = self._sync()
        self.assertEqual(log.state, 'failed')
        self.assertEqual(self.config.last_source_id, 0)      # next run retries once mapped
        self.employee.biometric_id = '2564'
        log, _conn = self._sync()
        self.assertEqual(log.created_count, WORKING - REJECTED)

    def test_only_non_working_rows_advances_watermark(self):
        log, _conn = self._sync(rows=sample_rows(SAMPLE[:1]))
        self.assertEqual((log.state, log.received_count, log.skipped_count), ('success', 0, 1))
        self.assertEqual(self.config.last_source_id, 2959)

    def test_missing_checkout_creates_open_attendance(self):
        rows = [Row(3001, datetime(2026, 10, 30), 2564, '2026-10-30 10:00:00', D1, NONE, None)]
        log, _conn = self._sync(rows=rows)
        self.assertEqual(log.created_count, 1)
        self.assertFalse(self._attendances().check_out)
        self.assertEqual(self._attendances().attendance_status, 'incomplete')

    def test_missing_checkin_is_rejected(self):
        rows = [Row(3002, datetime(2026, 10, 30), 2564, NONE, None, '2026-10-30 18:00:00', D1)]
        log, _conn = self._sync(rows=rows)
        self.assertEqual((log.state, log.failed_count), ('failed', 1))
        self.assertIn('check_in', log.line_ids.message)

    def test_connection_failure_is_logged_and_watermark_kept(self):
        self.config.last_source_id = 100
        with patch.object(self.provider_cls, '_connect', side_effect=UserError("Could not connect")):
            log = self.env['attendance.sync.service']._run_sync(self.config)
        self.assertEqual(log.state, 'failed')
        self.assertIn('Could not connect', log.message)
        self.assertEqual(self.config.last_source_id, 100)

    def test_query_failure_closes_connection(self):
        conn = FakeConnection([])
        conn._cursor.execute = lambda *a: (_ for _ in ()).throw(RuntimeError("timeout expired"))
        log, _conn = self._sync(connection=conn)
        self.assertEqual(log.state, 'failed')
        self.assertIn('timeout expired', log.message)
        self.assertTrue(conn.closed)

    # -- configuration and secrets ------------------------------------------------

    def test_connection_string_uses_environment_secret(self):
        provider = self.env['attendance.provider.sqlserver']
        with patch.dict(os.environ, {'SQL_SERVER_PASSWORD': 'p}a;ss'}, clear=False):
            conn_str = provider._build_connection_string(self.config)
        self.assertIn('PWD={p}}a;ss}', conn_str)
        self.assertIn('SERVER=10.0.1.25,1433', conn_str)
        self.assertIn('DRIVER={ODBC Driver 18 for SQL Server}', conn_str)
        self.assertIn('Encrypt=yes', conn_str)
        self.assertIn('TrustServerCertificate=no', conn_str)    # never disabled by default
        self.assertNotIn('p}a;ss', str(self.config.read()))     # nothing secret stored in Odoo

    def test_environment_overrides_fields(self):
        provider = self.env['attendance.provider.sqlserver']
        env = {'SQL_SERVER_PASSWORD': 'x', 'SQL_SERVER_HOST': '10.9.9.9', 'SQL_SERVER_PORT': '14330',
               'SQL_SERVER_ENCRYPT': 'false', 'SQL_SERVER_TRUST_CERTIFICATE': 'true'}
        with patch.dict(os.environ, env):
            conn_str = provider._build_connection_string(self.config)
        self.assertIn('SERVER=10.9.9.9,14330', conn_str)
        self.assertIn('Encrypt=no', conn_str)
        self.assertIn('TrustServerCertificate=yes', conn_str)

    def test_missing_password_is_a_clear_error_and_not_logged(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('SQL_SERVER_PASSWORD', None)
            log = self.env['attendance.sync.service']._run_sync(self.config)
        self.assertEqual(log.state, 'failed')
        self.assertIn('SQL_SERVER_PASSWORD', log.message)

    def test_host_injection_is_rejected(self):
        self.config.sql_host = '10.0.0.1;Server=evil'
        with patch.dict(os.environ, {'SQL_SERVER_PASSWORD': 'x'}), self.assertRaises(UserError):
            self.env['attendance.provider.sqlserver']._build_connection_string(self.config)

    def test_table_name_is_validated(self):
        for bad in ('x; DROP TABLE y', 'a b', "t']", ''):
            with self.assertRaises(ValidationError, msg=bad):
                self.config.sql_table = bad
        self.config.sql_table = 'dbo.attendanceLogs'

    def test_missing_pyodbc_gives_clear_error(self):
        with patch.dict(sys.modules, {'pyodbc': None}), patch.dict(os.environ, {'SQL_SERVER_PASSWORD': 'x'}), \
                self.assertRaises(UserError) as ctx:
            self.env['attendance.provider.sqlserver']._connect(self.config)
        self.assertIn('pyodbc', str(ctx.exception))

    # -- dummy mode and source switch ---------------------------------------------

    def test_attendance_source_env_selects_cron_providers(self):
        dummy = self.env['attendance.sync.config'].create({'name': 'd', 'code': 'dtest', 'provider_type': 'dummy_api'})
        calls = []
        service = self.env.registry['attendance.sync.service']
        with patch.object(service, '_run_sync', side_effect=lambda config, **kw: calls.append(config.id)):
            with patch.dict(os.environ, {'ATTENDANCE_SOURCE': 'sqlserver'}):
                self.env['attendance.sync.config']._cron_run_sync()
            self.assertIn(self.config.id, calls)
            self.assertNotIn(dummy.id, calls)
            calls.clear()
            with patch.dict(os.environ, {'ATTENDANCE_SOURCE': 'dummy'}):
                self.env['attendance.sync.config']._cron_run_sync()
            self.assertIn(dummy.id, calls)
            self.assertNotIn(self.config.id, calls)
            calls.clear()
            with patch.dict(os.environ, {'ATTENDANCE_SOURCE': 'bogus'}):
                self.env['attendance.sync.config']._cron_run_sync()
            self.assertFalse(calls)

    def test_dummy_provider_still_returns_batch_contract(self):
        dummy = self.env['attendance.sync.config'].create({'name': 'd2', 'code': 'dtest2', 'provider_type': 'dummy_api'})
        provider = self.env.registry['attendance.provider.dummy_api']
        with patch.object(provider, '_fetch_records', return_value=[]):
            self.assertEqual(self.env['attendance.provider.dummy_api']._fetch_batch(
                dummy, datetime(2026, 1, 1).date(), datetime(2026, 1, 2).date()), ([], None, 0))
