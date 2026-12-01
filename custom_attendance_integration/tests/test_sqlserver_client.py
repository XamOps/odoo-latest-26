# -*- coding: utf-8 -*-
"""SQL Server client and diagnostic tests. pyodbc, DNS and TCP are mocked: no driver or network needed."""
import os
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from odoo import tools
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import isolate_environment

from ..services import sql_server_client as client

SECRET = 'S3cr3t!pw;}'
GOOD = client.Settings(host='10.0.1.25', port=1433, database='Biometric', username='odoo_ro', password=SECRET)
COLUMN_ROWS = [(c,) for c in client.ATTENDANCE_LOG_COLUMNS] + [('PunchRecords',), ('Status',)]


class FakeError(Exception):
    pass


class FakeCursor:
    def __init__(self, answers):
        self.answers, self.sql, self.closed, self._last = answers, [], False, None

    def execute(self, sql, *params):
        self.sql.append(sql)
        for key, value in self.answers.items():
            if key in sql:
                if isinstance(value, Exception):
                    raise value
                self._last = value
                return self
        raise AssertionError("unexpected SQL: %s" % sql)

    def fetchone(self):
        return self._last[0] if self._last else None

    def fetchall(self):
        return self._last

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self._cursor, self.closed, self.timeout = cursor, False, None

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True


def answers(**overrides):
    base = {
        'DB_NAME()': [('Biometric', '16.0.1000.6', 'Express Edition (64-bit)')],
        'INFORMATION_SCHEMA.TABLES': [('dbo', 'attendanceLogs')],
        'INFORMATION_SCHEMA.COLUMNS': COLUMN_ROWS,
        'HAS_PERMS_BY_NAME': [(1, 0, 0, 0)],
    }
    base.update(overrides)
    return base


def fake_pyodbc(drivers=(client.DEFAULT_DRIVER,), connect_error=None, cursor=None):
    calls = {}

    def connect(conn_str, timeout=None, autocommit=None):
        calls.update(conn_str=conn_str, timeout=timeout, autocommit=autocommit)
        if connect_error:
            raise connect_error
        calls['connection'] = FakeConnection(cursor or FakeCursor(answers()))
        return calls['connection']

    module = SimpleNamespace(Error=FakeError, version='5.2.0', drivers=lambda: list(drivers), connect=connect)
    return module, calls


class FakeSocket:
    def close(self):
        pass


@tagged('post_install', '-at_install')
class TestSqlServerClient(TransactionCase):

    def setUp(self):
        super().setUp()
        isolate_environment(self)

    def _diagnose(self, settings=GOOD, pyodbc=None, dns=None, tcp=None, table='attendanceLogs'):
        dns = dns or (lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.1.25', 1433))])
        tcp = tcp or (lambda *a, **k: FakeSocket())
        module = pyodbc or fake_pyodbc()[0]
        with patch.object(client.socket, 'getaddrinfo', side_effect=dns) as m_dns, \
                patch.object(client.socket, 'create_connection', side_effect=tcp) as m_tcp, \
                patch.object(client, 'load_pyodbc', return_value=module):
            steps = client.diagnose(settings, table=table)
        report = client.format_report(steps)
        self.assertNotIn(SECRET, report)
        return steps, report, m_dns, m_tcp

    def _last(self, steps):
        return steps[-1]['step'], steps[-1]['status']

    # 1 configuration is loaded
    def test_settings_from_environment(self):
        env = {'SQL_SERVER_HOST': ' 10.0.1.25 ', 'SQL_SERVER_PORT': '14330', 'SQL_SERVER_DATABASE': 'Biometric',
               'SQL_SERVER_USERNAME': 'odoo_ro', 'SQL_SERVER_PASSWORD': SECRET, 'SQL_SERVER_ENCRYPT': 'no',
               'SQL_SERVER_TRUST_CERTIFICATE': 'yes', 'SQL_SERVER_CONNECTION_TIMEOUT': '15', 'SQL_SERVER_QUERY_TIMEOUT': '45'}
        s = client.settings_from_env(env)
        self.assertEqual((s.host, s.port, s.database, s.username, s.password), ('10.0.1.25', 14330, 'Biometric', 'odoo_ro', SECRET))
        self.assertEqual((s.encrypt, s.trust_certificate, s.connect_timeout, s.query_timeout), (False, True, 15, 45))
        self.assertEqual(s.driver, client.DEFAULT_DRIVER)
        self.assertNotIn(SECRET, repr(s))
        self.assertNotIn(SECRET, s.describe())
        # defaults (e.g. Odoo fields) are used when a variable is unset; password never comes from defaults
        s2 = client.settings_from_env({}, host='h1', database='d', username='u')
        self.assertEqual((s2.host, s2.password, s2.encrypt, s2.trust_certificate), ('h1', '', True, False))

    def test_invalid_environment_values(self):
        with self.assertRaises(client.SqlServerError):
            client.settings_from_env({'SQL_SERVER_PORT': 'abc'})
        with self.assertRaises(client.SqlServerError):
            client.settings_from_env({'SQL_SERVER_ENCRYPT': 'maybe'})

    def test_connection_string(self):
        conn_str = client.connection_string(GOOD)
        self.assertIn('DRIVER={ODBC Driver 18 for SQL Server}', conn_str)
        self.assertIn('SERVER=10.0.1.25,1433', conn_str)
        self.assertIn('PWD={S3cr3t!pw;}}}', conn_str)          # escaped
        self.assertIn('Encrypt=yes', conn_str)
        self.assertIn('TrustServerCertificate=no', conn_str)
        self.assertNotIn('HostnameInCertificate', conn_str)     # only sent when configured
        self.assertNotIn(SECRET, client.sanitize(conn_str, GOOD))
        self.assertNotIn('S3cr3t', client.sanitize(conn_str))   # pattern-based even without settings

    def test_tunnel_keeps_certificate_validation(self):
        env = {'SQL_SERVER_HOST': '127.0.0.1', 'SQL_SERVER_PORT': '14330', 'SQL_SERVER_DATABASE': 'Biometric',
               'SQL_SERVER_USERNAME': 'odoo_ro', 'SQL_SERVER_PASSWORD': SECRET,
               'SQL_SERVER_HOSTNAME_IN_CERTIFICATE': 'sql01.corp.example.com'}
        s = client.settings_from_env(env)
        conn_str = client.connection_string(s)
        self.assertIn('SERVER=127.0.0.1,14330', conn_str)
        self.assertIn('Encrypt=yes', conn_str)
        self.assertIn('TrustServerCertificate=no', conn_str)
        self.assertIn('HostnameInCertificate=sql01.corp.example.com', conn_str)
        self.assertIn('hostname_in_certificate=sql01.corp.example.com', s.describe())
        bad = client.settings_from_env({**env, 'SQL_SERVER_HOSTNAME_IN_CERTIFICATE': 'x;Encrypt=no'})
        self.assertTrue(any('HOSTNAME_IN_CERTIFICATE' in p for p in bad.problems()))
        with self.assertRaises(client.SqlServerError):
            client.connection_string(bad)

    def test_certificate_errors_point_to_validating_fixes(self):
        untrusted = client.explain(FakeError('08001', 'SSL Provider: [error:0A000086:SSL routines::certificate verify '
                                                      'failed:unable to get local issuer certificate]'), GOOD)
        self.assertIn('not trusted', untrusted)
        self.assertIn('SSL_CERT_FILE', untrusted)
        mismatch = client.explain(FakeError('08001', 'SSL Provider: certificate verify failed: Hostname mismatch'), GOOD)
        self.assertIn('SQL_SERVER_HOSTNAME_IN_CERTIFICATE', mismatch)

    # 2 missing configuration
    def test_missing_configuration_stops_before_network(self):
        steps, report, m_dns, m_tcp = self._diagnose(settings=client.Settings())
        self.assertEqual(self._last(steps), ('configuration', 'failed'))
        for name in ('SQL_SERVER_HOST', 'SQL_SERVER_DATABASE', 'SQL_SERVER_USERNAME', 'SQL_SERVER_PASSWORD'):
            self.assertIn(name, report)
        m_dns.assert_not_called()
        m_tcp.assert_not_called()

    # 5 invalid port / host characters
    def test_invalid_port_and_host(self):
        for settings, text in ((client.Settings(**{**GOOD.__dict__, 'port': 70000}), 'SQL_SERVER_PORT'),
                               (client.Settings(**{**GOOD.__dict__, 'host': 'x;Server=evil'}), 'invalid characters')):
            steps, report, m_dns, _m = self._diagnose(settings=settings)
            self.assertEqual(self._last(steps), ('configuration', 'failed'))
            self.assertIn(text, report)
            m_dns.assert_not_called()
        with self.assertRaises(client.SqlServerError):
            client.connection_string(client.Settings(**{**GOOD.__dict__, 'port': 0}))

    # 4 invalid hostname
    def test_unresolvable_host(self):
        steps, report, _d, m_tcp = self._diagnose(dns=socket.gaierror(8, 'nodename nor servname provided'))
        self.assertEqual(self._last(steps), ('dns', 'failed'))
        m_tcp.assert_not_called()

    def test_tcp_port_unreachable(self):
        steps, report, _d, _t = self._diagnose(tcp=ConnectionRefusedError(61, 'Connection refused'))
        self.assertEqual(self._last(steps), ('tcp', 'failed'))
        self.assertIn('security group', report)
        steps, report, _d, _t = self._diagnose(tcp=socket.timeout('timed out'))
        self.assertEqual(self._last(steps), ('tcp', 'failed'))

    # 3 missing ODBC driver / pyodbc
    def test_missing_driver_detected(self):
        module, _calls = fake_pyodbc(drivers=('ODBC Driver 17 for SQL Server',))
        steps, report, _d, _t = self._diagnose(pyodbc=module)
        self.assertEqual(self._last(steps), ('driver', 'failed'))
        self.assertIn('ODBC Driver 17 for SQL Server', report)

    def test_pyodbc_pooling_disabled(self):
        try:
            import pyodbc  # noqa: F401
        except ImportError:
            self.skipTest("pyodbc not installed")
        self.assertFalse(client.load_pyodbc().pooling, "closed connections must really close")

    def test_missing_pyodbc_detected(self):
        with patch.object(client.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('10.0.1.25', 1433))]), \
                patch.object(client.socket, 'create_connection', return_value=FakeSocket()), \
                patch.dict('sys.modules', {'pyodbc': None}):
            steps = client.diagnose(GOOD)
        self.assertEqual(self._last(steps), ('driver', 'failed'))
        self.assertIn('pip install pyodbc', steps[-1]['detail'])

    # 6 invalid credentials (message sanitized)
    def test_invalid_credentials(self):
        err = FakeError('28000', "[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]Login failed for user "
                                 "'odoo_ro'. (18456) PWD=%s" % SECRET)
        steps, report, _d, _t = self._diagnose(pyodbc=fake_pyodbc(connect_error=err)[0])
        self.assertEqual(self._last(steps), ('login', 'failed'))
        self.assertIn('Authentication failed', report)
        self.assertNotIn("'odoo_ro'", report)

    def test_tls_and_driver_errors_are_explained(self):
        cases = {
            FakeError('08001', 'SSL Provider: [error:0A000086:SSL routines::certificate verify failed]'): 'not trusted',
            FakeError('01000', "[unixODBC][Driver Manager]Can't open lib 'ODBC Driver 18 for SQL Server'"): 'odbcinst',
            FakeError('HYT00', 'Login timeout expired'): 'Timed out',
            FakeError('42000', 'Cannot open database "Biometric" requested by the login. (4060)'): 'cannot open database',
        }
        for err, text in cases.items():
            steps, report, _d, _t = self._diagnose(pyodbc=fake_pyodbc(connect_error=err)[0])
            self.assertEqual(self._last(steps), ('login', 'failed'))
            self.assertIn(text, report)

    # 7, 8, 9 database access, read-only queries, resources closed
    def test_full_success_is_read_only_and_closes_resources(self):
        cursor = FakeCursor(answers())
        module, calls = fake_pyodbc(cursor=cursor)
        steps, report, _d, _t = self._diagnose(pyodbc=module)
        self.assertEqual([s['step'] for s in steps],
                         ['configuration', 'dns', 'tcp', 'driver', 'login', 'database', 'table', 'columns',
                          'read access', 'read-only login'])
        self.assertTrue(all(s['status'] == 'ok' for s in steps), report)
        self.assertIn('16.0.1000.6', report)
        self.assertTrue(all(sql.lstrip().upper().startswith('SELECT') for sql in cursor.sql), cursor.sql)
        self.assertTrue(cursor.closed and calls['connection'].closed)
        self.assertEqual((calls['timeout'], calls['connection'].timeout, calls['autocommit']), (10, 30, True))
        self.assertEqual(client.summary(steps)[0], 'ok')

    def test_wrong_database_table_and_columns(self):
        for over, step in (({'DB_NAME()': [('master', '16.0', 'Express')]}, 'database'),
                           ({'INFORMATION_SCHEMA.TABLES': []}, 'table'),
                           ({'INFORMATION_SCHEMA.TABLES': [('dbo', 'attendanceLogs'), ('hr', 'attendanceLogs')]}, 'table'),
                           ({'INFORMATION_SCHEMA.COLUMNS': [('AttendanceLogId',)]}, 'columns'),
                           ({'HAS_PERMS_BY_NAME': [(0, 0, 0, 0)]}, 'read access')):
            cursor = FakeCursor(answers(**over))
            module, calls = fake_pyodbc(cursor=cursor)
            steps, report, _d, _t = self._diagnose(pyodbc=module)
            self.assertEqual(self._last(steps), (step, 'failed'), report)
            self.assertTrue(cursor.closed and calls['connection'].closed)

    def test_query_error_during_diagnostic_closes_resources(self):
        cursor = FakeCursor(answers(**{'DB_NAME()': FakeError('42000', 'permission denied')}))
        module, calls = fake_pyodbc(cursor=cursor)
        steps, report, _d, _t = self._diagnose(pyodbc=module)
        self.assertEqual(self._last(steps), ('query', 'failed'))
        self.assertTrue(cursor.closed and calls['connection'].closed)

    def test_write_permissions_are_a_warning(self):
        module, _calls = fake_pyodbc(cursor=FakeCursor(answers(HAS_PERMS_BY_NAME=[(1, 1, 1, 0)])))
        steps, report, _d, _t = self._diagnose(pyodbc=module)
        self.assertEqual(self._last(steps), ('read-only login', 'warning'))
        self.assertIn('INSERT/UPDATE', report)
        self.assertEqual(client.summary(steps)[0], 'warning')

    # isolation and portability (static checks)
    def test_client_is_independent_of_odoo_and_os(self):
        source = Path(client.__file__).read_text()
        for forbidden in ('import odoo', 'from odoo', 'psycopg2', '.cr.', 'db_host', '/usr/', '/opt/', 'C:\\'):
            self.assertNotIn(forbidden, source, forbidden)

    def test_standalone_script_reports_missing_configuration(self):
        import runpy
        script = Path(client.__file__).resolve().parent.parent / 'scripts' / 'sqlserver_diagnose.py'
        env = {k: v for k, v in os.environ.items() if not k.startswith('SQL_SERVER_')}
        with patch.dict(os.environ, env, clear=True), patch('sys.argv', [str(script)]), \
                self.assertRaises(SystemExit) as ctx:
            runpy.run_path(str(script), run_name='__main__')
        self.assertEqual(ctx.exception.code, 1)


@tagged('post_install', '-at_install')
class TestSqlServerIsolation(TransactionCase):
    """The external connection never affects Odoo's PostgreSQL connection or other providers."""

    def setUp(self):
        super().setUp()
        isolate_environment(self)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Config = cls.env['attendance.sync.config']
        cls.sql = Config.create({'name': 'SQL', 'code': 'iso_sql', 'provider_type': 'sqlserver',
                                 'sql_host': '10.0.1.25', 'sql_database': 'Biometric', 'sql_username': 'odoo_ro'})
        cls.dummy = Config.create({'name': 'Dummy', 'code': 'iso_dummy', 'provider_type': 'dummy_api'})
        cls.officer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'iso officer', 'login': 'iso_officer', 'group_ids': [
                (4, cls.env.ref('base.group_user').id), (4, cls.env.ref('hr_attendance.group_hr_attendance_user').id)]})

    def test_unavailable_sql_server_does_not_break_odoo_or_other_providers(self):
        db_settings = {k: tools.config.get(k) for k in ('db_host', 'db_port', 'db_user', 'db_name')}
        dummy_provider = self.env.registry['attendance.provider.dummy_api']
        err = FakeError('08001', 'TCP Provider: Error code 0x2749 PWD=%s' % SECRET)
        with patch.dict(os.environ, {'SQL_SERVER_PASSWORD': SECRET, 'ATTENDANCE_SOURCE': ''}), \
                patch.object(client, 'load_pyodbc', return_value=fake_pyodbc(connect_error=err)[0]), \
                patch.object(dummy_provider, '_fetch_records', return_value=[]):
            self.env['attendance.sync.config']._cron_run_sync()
        sql_log = self.env['attendance.sync.log'].search([('config_id', '=', self.sql.id)], limit=1)
        dummy_log = self.env['attendance.sync.log'].search([('config_id', '=', self.dummy.id)], limit=1)
        self.assertEqual(sql_log.state, 'failed')
        self.assertIn('Cannot reach SQL Server', sql_log.message)
        self.assertNotIn(SECRET, sql_log.message)
        self.assertEqual(dummy_log.state, 'success')
        # Odoo's own PostgreSQL connection is untouched and still works
        self.env.cr.execute("SELECT 1")
        self.assertEqual(self.env.cr.fetchone()[0], 1)
        self.assertEqual(db_settings, {k: tools.config.get(k) for k in db_settings})
        self.assertTrue(self.env['res.partner'].search_count([]) > 0)

    def test_run_diagnostics_action(self):
        with patch.dict(os.environ, {'SQL_SERVER_PASSWORD': SECRET}), \
                patch.object(client.socket, 'getaddrinfo', side_effect=socket.gaierror(8, 'unknown host')):
            action = self.sql.action_test_connection()
        self.assertEqual(action['params']['type'], 'danger')
        self.assertIn('dns', self.sql.diagnostic_report)
        self.assertNotIn(SECRET, self.sql.diagnostic_report)
        self.assertTrue(self.sql.diagnostic_date)

    def test_run_diagnostics_is_admin_only(self):
        with self.assertRaises(AccessError):
            self.sql.with_user(self.officer).action_test_connection()

    def test_bad_environment_value_is_a_clean_error(self):
        with patch.dict(os.environ, {'SQL_SERVER_PORT': 'abc', 'SQL_SERVER_PASSWORD': 'x'}):
            with self.assertRaises(UserError):
                self.env['attendance.provider.sqlserver']._build_connection_string(self.sql)
            steps = self.env['attendance.provider.sqlserver']._diagnose(self.sql)
        self.assertEqual(steps[-1]['status'], 'failed')
        self.assertIn('SQL_SERVER_PORT', steps[-1]['detail'])
