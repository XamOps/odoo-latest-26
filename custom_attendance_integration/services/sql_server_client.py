# -*- coding: utf-8 -*-
"""Read-only Microsoft SQL Server client of custom_attendance_integration.

* No Odoo import and no PostgreSQL access: this connection is completely separate from Odoo's database
  (Odoo's database settings and cursor are never used here).
* Used by the SQL Server provider inside Odoo and by ``scripts/sqlserver_diagnose.py`` outside Odoo.
* Works the same on macOS and Linux: it only needs ``pyodbc`` plus unixODBC and the Microsoft ODBC
  Driver 18 for SQL Server, located by *driver name* (no OS-specific paths).
* ``pyodbc`` is imported lazily, so Odoo and this module still load when it is not installed.
* Error messages never contain the password (or the quoted username).
"""
import os
import re
import socket
from dataclasses import dataclass, field

DEFAULT_DRIVER = 'ODBC Driver 18 for SQL Server'
DEFAULT_PORT = 1433
DEFAULT_CONNECT_TIMEOUT = 10
DEFAULT_QUERY_TIMEOUT = 30

# Environment variables (the single naming convention of this module).
ENV_HOST = 'SQL_SERVER_HOST'
ENV_PORT = 'SQL_SERVER_PORT'
ENV_DATABASE = 'SQL_SERVER_DATABASE'
ENV_USERNAME = 'SQL_SERVER_USERNAME'
ENV_PASSWORD = 'SQL_SERVER_PASSWORD'
ENV_DRIVER = 'SQL_SERVER_DRIVER'
ENV_ENCRYPT = 'SQL_SERVER_ENCRYPT'
ENV_TRUST_CERTIFICATE = 'SQL_SERVER_TRUST_CERTIFICATE'
# Name expected in the server certificate when it differs from the host (e.g. 127.0.0.1 through an SSH tunnel)
ENV_HOSTNAME_IN_CERTIFICATE = 'SQL_SERVER_HOSTNAME_IN_CERTIFICATE'
ENV_CONNECT_TIMEOUT = 'SQL_SERVER_CONNECTION_TIMEOUT'
ENV_QUERY_TIMEOUT = 'SQL_SERVER_QUERY_TIMEOUT'
ENV_TABLE = 'SQL_SERVER_TABLE'

# Columns of the biometric attendanceLogs table that the provider reads (verified on real sample data).
ATTENDANCE_LOG_COLUMNS = ('AttendanceLogId', 'AttendanceDate', 'EmployeeId',
                          'InTime', 'InDeviceId', 'OutTime', 'OutDeviceId')

HOST_RE = re.compile(r'^[A-Za-z0-9_.\-]+$')
TABLE_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$')
TRUE_VALUES = ('1', 'true', 'yes', 'on')
FALSE_VALUES = ('0', 'false', 'no', 'off')


class SqlServerError(Exception):
    """A connection or query problem. The message is safe to show and log (no secrets)."""


def parse_bool(value, name):
    value = str(value).strip().lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    raise SqlServerError("%s must be yes/no (or true/false)." % name)


def parse_int(value, name):
    try:
        return int(str(value).strip())
    except ValueError:
        raise SqlServerError("%s must be a whole number." % name) from None


@dataclass(frozen=True)
class Settings:
    host: str = ''
    port: int = DEFAULT_PORT
    database: str = ''
    username: str = ''
    password: str = field(default='', repr=False)
    driver: str = DEFAULT_DRIVER
    encrypt: bool = True
    trust_certificate: bool = False
    hostname_in_certificate: str = ''
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT
    query_timeout: int = DEFAULT_QUERY_TIMEOUT

    def problems(self):
        """Configuration errors, named after their environment variables. Never includes values of secrets."""
        out = []
        for name, value in ((ENV_HOST, self.host), (ENV_DATABASE, self.database),
                            (ENV_USERNAME, self.username), (ENV_PASSWORD, self.password), (ENV_DRIVER, self.driver)):
            if not value:
                out.append("%s is not set" % name)
        if self.host and not HOST_RE.match(self.host):
            out.append("%s contains invalid characters (use a host name or IP address; set the port separately)" % ENV_HOST)
        if not isinstance(self.port, int) or not 0 < self.port < 65536:
            out.append("%s must be between 1 and 65535" % ENV_PORT)
        for name, value in ((ENV_CONNECT_TIMEOUT, self.connect_timeout), (ENV_QUERY_TIMEOUT, self.query_timeout)):
            if not isinstance(value, int) or value < 1:
                out.append("%s must be a positive number of seconds" % name)
        if self.hostname_in_certificate and not HOST_RE.match(self.hostname_in_certificate):
            out.append("%s contains invalid characters (use the DNS name from the certificate)" % ENV_HOSTNAME_IN_CERTIFICATE)
        if self.driver and ('{' in self.driver or '}' in self.driver or ';' in self.driver):
            out.append("%s contains invalid characters" % ENV_DRIVER)
        return out

    def describe(self):
        """Safe one-line summary for logs and diagnostics."""
        return ("host=%s port=%s database=%s username=%s password_set=%s driver=%r encrypt=%s trust_certificate=%s "
                "hostname_in_certificate=%s connect_timeout=%ss query_timeout=%ss" % (
                    self.host or '-', self.port, self.database or '-', 'set' if self.username else 'not set',
                    'yes' if self.password else 'no', self.driver, 'yes' if self.encrypt else 'no',
                    'yes' if self.trust_certificate else 'no', self.hostname_in_certificate or '-',
                    self.connect_timeout, self.query_timeout))


def settings_from_env(environ, **defaults):
    """Settings from SQL_SERVER_* variables; ``defaults`` (e.g. Odoo field values) are used when a variable is unset."""
    def raw(name):
        value = environ.get(name)
        return value.strip() if value is not None and value.strip() else None

    values = dict(defaults)
    for key, name in (('host', ENV_HOST), ('database', ENV_DATABASE), ('username', ENV_USERNAME), ('driver', ENV_DRIVER),
                      ('hostname_in_certificate', ENV_HOSTNAME_IN_CERTIFICATE)):
        if raw(name) is not None:
            values[key] = raw(name)
    for key, name in (('port', ENV_PORT), ('connect_timeout', ENV_CONNECT_TIMEOUT), ('query_timeout', ENV_QUERY_TIMEOUT)):
        if raw(name) is not None:
            values[key] = parse_int(raw(name), name)
    for key, name in (('encrypt', ENV_ENCRYPT), ('trust_certificate', ENV_TRUST_CERTIFICATE)):
        if raw(name) is not None:
            values[key] = parse_bool(raw(name), name)
    values['password'] = environ.get(ENV_PASSWORD) or ''   # password: environment only, never a stored field
    return Settings(**{k: v for k, v in values.items() if v is not None})


def _braced(value):
    """Escape a value for an ODBC connection string."""
    return '{%s}' % str(value).replace('}', '}}')


def connection_string(settings):
    problems = settings.problems()
    if problems:
        raise SqlServerError("SQL Server configuration incomplete: %s." % '; '.join(problems))
    yes_no = lambda flag: 'yes' if flag else 'no'  # noqa: E731
    parts = [
        'DRIVER=%s' % _braced(settings.driver),
        'SERVER=%s,%d' % (settings.host, settings.port),
        'DATABASE=%s' % _braced(settings.database),
        'UID=%s' % _braced(settings.username),
        'PWD=%s' % _braced(settings.password),
        'Encrypt=%s' % yes_no(settings.encrypt),
        'TrustServerCertificate=%s' % yes_no(settings.trust_certificate),
    ]
    if settings.hostname_in_certificate:   # Driver 18+: validate against this name instead of SERVER
        parts.append('HostnameInCertificate=%s' % settings.hostname_in_certificate)
    parts.append('APP=odoo-custom_attendance_integration')
    return ';'.join(parts)


_PWD_RE = re.compile(r'(?i)\b(PWD|Password)\s*=\s*(\{(?:[^}]|\}\})*\}|[^;]*)')


def sanitize(text, settings=None):
    """Remove secrets from a message before it is shown or logged."""
    text = str(text)
    if settings is not None:
        if settings.password:
            text = text.replace(settings.password, '***')
        if settings.username:
            text = text.replace("'%s'" % settings.username, "'***'").replace('"%s"' % settings.username, '"***"')
    text = _PWD_RE.sub(r'\1=***', text)
    return text[:1000]


def load_pyodbc():
    try:
        import pyodbc
    except ImportError:
        raise SqlServerError(
            "The Python package 'pyodbc' is not installed in this Python environment (pip install pyodbc). "
            "It also needs unixODBC and the 'Microsoft ODBC Driver 18 for SQL Server'.") from None
    # ODBC connection pooling would keep "closed" connections open in the long-running Odoo process
    # (idle authenticated sessions, stale after a server restart). Syncs are infrequent: no pooling.
    # Must be set before the first connection of the process; only this module uses pyodbc.
    pyodbc.pooling = False
    return pyodbc


def explain(exc, settings):
    """Readable, secret-free explanation of a pyodbc error."""
    args = getattr(exc, 'args', ()) or ()
    state = str(args[0]) if args else ''
    message = str(args[1]) if len(args) > 1 else str(exc)
    low = message.lower()
    if "can't open lib" in low or state == 'IM002' or 'data source name not found' in low:
        hint = "ODBC driver %r is not installed or not registered (check: odbcinst -q -d)" % settings.driver
    elif state == '28000' or 'login failed' in low:
        hint = ("Authentication failed: check the username/password, that SQL Server and Windows Authentication "
                "mode is enabled, and that the login is enabled")
    elif 'cannot open database' in low or '4060' in message:
        hint = "The login is valid but cannot open database %r (missing database user or wrong name)" % settings.database
    elif 'hostname' in low or 'host name' in low or 'does not match' in low:
        hint = ("TLS: the certificate name does not match %r. Set %s to the DNS name in the SQL Server "
                "certificate (needed through an SSH tunnel)" % (settings.hostname_in_certificate or settings.host,
                                                               ENV_HOSTNAME_IN_CERTIFICATE))
    elif 'certificate' in low or 'ssl' in low or 'tls' in low:
        hint = ("TLS: the SQL Server certificate is not trusted by this machine (self-signed, private CA, or an "
                "empty OpenSSL trust store). Add its CA/certificate to the trust store or to the bundle named by "
                "SSL_CERT_FILE. %s=yes disables validation; use it only as an explicit, temporary decision"
                % ENV_TRUST_CERTIFICATE)
    elif state in ('HYT00', 'HYT01') or 'timeout' in low:
        hint = "Timed out: SQL Server did not answer in time (network, firewall, or server load)"
    elif state.startswith('08'):
        hint = "Cannot reach SQL Server (network path, port, firewall, or TCP/IP disabled on the instance)"
    else:
        hint = "SQL Server error"
    return sanitize("%s [%s]: %s" % (hint, state or '-', message), settings)


def open_connection(settings):
    """Open a connection (caller closes it). Raises SqlServerError with a safe message."""
    conn_str = connection_string(settings)
    pyodbc = load_pyodbc()
    try:
        connection = pyodbc.connect(conn_str, timeout=settings.connect_timeout, autocommit=True)
    except pyodbc.Error as exc:
        raise SqlServerError(explain(exc, settings)) from None
    connection.timeout = settings.query_timeout
    return connection


def split_table(table):
    if not table or not TABLE_RE.match(table):
        raise SqlServerError("Invalid table name %r (use name or schema.name)." % table)
    parts = table.split('.')
    return (parts[0], parts[1]) if len(parts) == 2 else (None, parts[0])


def quoted_table(table):
    schema, name = split_table(table)
    return ('[%s].[%s]' % (schema, name)) if schema else '[%s]' % name


# ----------------------------------------------------------------------------------------------------------------------
# Diagnostics (read-only: only SELECT statements against metadata and the table)
# ----------------------------------------------------------------------------------------------------------------------
OK, WARN, FAIL = 'ok', 'warning', 'failed'


def diagnose(settings, table='attendanceLogs', required_columns=ATTENDANCE_LOG_COLUMNS):
    """Check configuration, DNS, TCP, driver, login, database, table, columns and permissions in order.

    Returns a list of ``{'step', 'status', 'detail'}``. Stops at the first failure. Never writes anything.
    """
    steps = []

    def add(step, status, detail):
        steps.append({'step': step, 'status': status, 'detail': sanitize(detail, settings)})
        return status != FAIL

    problems = settings.problems()
    try:
        split_table(table)
    except SqlServerError as exc:
        problems.append(str(exc))
    trust = os.environ.get('SSL_CERT_FILE')
    detail = settings.describe() + ' ssl_cert_file=%s' % (trust or 'not set (OpenSSL default trust store)')
    if not add('configuration', FAIL if problems else OK, '; '.join(problems) if problems else detail):
        return steps

    try:
        infos = socket.getaddrinfo(settings.host, settings.port, type=socket.SOCK_STREAM)
        addresses = sorted({info[4][0] for info in infos})
    except (socket.gaierror, UnicodeError) as exc:
        add('dns', FAIL, "Cannot resolve %s: %s" % (settings.host, exc))
        return steps
    add('dns', OK, "%s resolves to %s" % (settings.host, ', '.join(addresses)))

    try:
        sock = socket.create_connection((settings.host, settings.port), timeout=settings.connect_timeout)
        sock.close()
    except OSError as exc:
        add('tcp', FAIL, "TCP %s:%s is not reachable (%s). Check the VPN/private network route, the AWS security "
                         "group, Windows Firewall, and that SQLEXPRESS listens on a fixed TCP port."
            % (settings.host, settings.port, exc or type(exc).__name__))
        return steps
    add('tcp', OK, "TCP %s:%s is reachable" % (settings.host, settings.port))

    try:
        pyodbc = load_pyodbc()
        drivers = list(pyodbc.drivers())
    except SqlServerError as exc:
        add('driver', FAIL, str(exc))
        return steps
    if settings.driver not in drivers:
        add('driver', FAIL, "ODBC driver %r is not installed. Installed ODBC drivers: %s"
            % (settings.driver, ', '.join(drivers) or 'none'))
        return steps
    add('driver', OK, "%s (pyodbc %s)" % (settings.driver, getattr(pyodbc, 'version', '?')))

    try:
        connection = open_connection(settings)
    except SqlServerError as exc:
        add('login', FAIL, str(exc))
        return steps
    add('login', OK, "Authenticated with encrypt=%s" % ('yes' if settings.encrypt else 'no'))

    cursor = None
    try:
        cursor = connection.cursor()
        _diagnose_database(cursor, settings, table, required_columns, add)
    except pyodbc.Error as exc:
        add('query', FAIL, explain(exc, settings))
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
    return steps


def _diagnose_database(cursor, settings, table, required_columns, add):
    row = cursor.execute(
        "SELECT DB_NAME(), CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128)), "
        "CAST(SERVERPROPERTY('Edition') AS nvarchar(128))").fetchone()
    db_name = row[0] if row else None
    same = bool(db_name) and db_name.lower() == settings.database.lower()
    if not add('database', OK if same else FAIL, "Current database %s (expected %s); SQL Server %s, %s"
               % (db_name, settings.database, row[1] if row else '?', row[2] if row else '?')):
        return
    schema, name = split_table(table)
    sql = "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = ?"
    params = [name]
    if schema:
        sql += " AND TABLE_SCHEMA = ?"
        params.append(schema)
    tables = cursor.execute(sql, *params).fetchall()
    if len(tables) != 1:
        if not tables:
            add('table', FAIL, "Table %s not found (or not visible to this login)" % table)
        else:
            add('table', FAIL, "Table name %s is ambiguous: %s; set it as schema.table"
                % (table, ', '.join('%s.%s' % (t[0], t[1]) for t in tables)))
        return
    found_schema, found_name = tables[0][0], tables[0][1]
    add('table', OK, "Found %s.%s" % (found_schema, found_name))
    columns = {r[0].lower() for r in cursor.execute(
        "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
        found_schema, found_name).fetchall()}
    missing = [c for c in required_columns if c.lower() not in columns]
    if not add('columns', FAIL if missing else OK, ("Missing columns: %s" % ', '.join(missing)) if missing
               else "All %d required columns present" % len(required_columns)):
        return
    full = '%s.%s' % (found_schema, found_name)
    perms = cursor.execute(
        "SELECT HAS_PERMS_BY_NAME(?, 'OBJECT', 'SELECT'), HAS_PERMS_BY_NAME(?, 'OBJECT', 'INSERT'), "
        "HAS_PERMS_BY_NAME(?, 'OBJECT', 'UPDATE'), HAS_PERMS_BY_NAME(?, 'OBJECT', 'DELETE')",
        full, full, full, full).fetchone()
    if not add('read access', OK if perms and perms[0] == 1 else FAIL,
               "The login can read %s" % full if perms and perms[0] == 1 else "The login cannot SELECT from %s" % full):
        return
    writes = [n for n, v in zip(('INSERT', 'UPDATE', 'DELETE'), perms[1:]) if v == 1]
    add('read-only login', WARN if writes else OK,
        ("The login can also %s on %s. This module never writes, but use a login with only db_datareader."
         % ('/'.join(writes), full)) if writes else "The login has no INSERT/UPDATE/DELETE on %s" % full)


def format_report(steps):
    return '\n'.join('[%s] %s: %s' % (s['status'].upper(), s['step'], s['detail']) for s in steps)


def summary(steps):
    failed = [s for s in steps if s['status'] == FAIL]
    if failed:
        return FAIL, "%s failed: %s" % (failed[0]['step'], failed[0]['detail'])
    warnings = [s for s in steps if s['status'] == WARN]
    if warnings:
        return WARN, "Connected with a warning: %s" % warnings[0]['detail']
    return OK, "All %d checks passed." % len(steps)
