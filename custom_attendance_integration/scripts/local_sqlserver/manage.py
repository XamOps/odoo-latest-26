#!/usr/bin/env python3
"""Local development SQL Server: schema, read-only login and dummy data. Never use against production.

Connects as `sa` through the module's own client, with encryption and certificate validation on.
Reads (environment only, nothing stored here):
  MSSQL_SA_PASSWORD                      admin password of the local container
  SQL_SERVER_HOST/PORT/USERNAME/PASSWORD read-only login to create (from attendance-sql.env)
  SQL_SERVER_HOSTNAME_IN_CERTIFICATE, SSL_CERT_FILE   TLS validation

    set -a; . config/attendance-sql.env; . config/mssql-local/sa.env; set +a
    python3 .../scripts/local_sqlserver/manage.py setup | seed | seed-increment | status

Refuses to run unless SQL_SERVER_HOST is 127.0.0.1/localhost and the database is attendance_test.
"""
import importlib.util
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATABASE = 'attendance_test'


def load_client():
    path = HERE.parent.parent / 'services' / 'sql_server_client.py'
    spec = importlib.util.spec_from_file_location('attendance_sql_server_client', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


client = load_client()


def batches(path):
    return [b.strip() for b in re.split(r'^\s*GO\s*$', path.read_text(), flags=re.M | re.I) if b.strip()]


def admin_settings():
    ro = client.settings_from_env(os.environ)
    if ro.host not in ('127.0.0.1', 'localhost') or ro.database != DATABASE:
        sys.exit("Refusing: this tool is for the local container only (host 127.0.0.1, database %s)." % DATABASE)
    sa_password = os.environ.get('MSSQL_SA_PASSWORD')
    if not sa_password:
        sys.exit("MSSQL_SA_PASSWORD is not set (load config/mssql-local/sa.env).")
    return ro, client.Settings(
        host=ro.host, port=ro.port, database='master', username='sa', password=sa_password, driver=ro.driver,
        encrypt=True, trust_certificate=False, hostname_in_certificate=ro.hostname_in_certificate,
        connect_timeout=ro.connect_timeout, query_timeout=60)


def run(cursor, sql, *params):
    cursor.execute(sql, *params)
    rows = []
    while True:
        if cursor.description:
            rows.extend(cursor.fetchall())
        if not cursor.nextset():
            return rows


def setup(cursor, ro):
    for batch in batches(HERE / '01_schema.sql'):
        run(cursor, batch)
    if not re.match(r'^[A-Za-z][A-Za-z0-9_]{2,63}$', ro.username):
        sys.exit("SQL_SERVER_USERNAME must be a simple login name.")
    if not ro.password:
        sys.exit("SQL_SERVER_PASSWORD (read-only login password) is not set.")
    run(cursor, """
        DECLARE @name sysname = ?, @pw nvarchar(128) = ?, @sql nvarchar(max);
        IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = @name)
            SET @sql = N'CREATE LOGIN ' + QUOTENAME(@name) + N' WITH PASSWORD = ' + QUOTENAME(@pw, '''')
                       + N', CHECK_POLICY = ON, DEFAULT_DATABASE = [attendance_test]';
        ELSE
            SET @sql = N'ALTER LOGIN ' + QUOTENAME(@name) + N' WITH PASSWORD = ' + QUOTENAME(@pw, '''');
        EXEC (@sql);
    """, ro.username, ro.password)
    run(cursor, """
        DECLARE @name sysname = ?;
        DECLARE @sql nvarchar(max) = N'USE [attendance_test];
            IF USER_ID(' + QUOTENAME(@name, '''') + N') IS NULL CREATE USER ' + QUOTENAME(@name) + N' FOR LOGIN ' + QUOTENAME(@name) + N';
            IF IS_ROLEMEMBER(''db_datareader'', ' + QUOTENAME(@name, '''') + N') = 0
                ALTER ROLE db_datareader ADD MEMBER ' + QUOTENAME(@name) + N';';
        EXEC (@sql);
    """, ro.username)
    print("setup: database %s, table dbo.attendanceLogs, login %s (db_datareader only)" % (DATABASE, ro.username))


def seed(cursor, filename):
    for batch in batches(HERE / filename):
        rows = run(cursor, batch)
        if rows:
            print("%s: inserted %s rows" % (filename, rows[-1][0]))


def status(cursor, ro):
    rows = run(cursor, """
        SELECT COUNT(*), MIN(AttendanceLogId), MAX(AttendanceLogId), COUNT(DISTINCT EmployeeId)
        FROM attendance_test.dbo.attendanceLogs""")
    print("rows=%s ids=%s..%s employees=%s" % tuple(rows[0]))
    roles = run(cursor, """
        SELECT r.name FROM attendance_test.sys.database_role_members m
        JOIN attendance_test.sys.database_principals r ON r.principal_id = m.role_principal_id
        JOIN attendance_test.sys.database_principals u ON u.principal_id = m.member_principal_id
        WHERE u.name = ?""", ro.username)
    print("%s database roles: %s" % (ro.username, ', '.join(r[0] for r in roles) or 'none'))


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if command not in ('setup', 'seed', 'seed-increment', 'status'):
        sys.exit(__doc__)
    ro, admin = admin_settings()
    try:
        connection = client.open_connection(admin)
    except client.SqlServerError as exc:
        sys.exit("Cannot connect as sa: %s" % exc)
    cursor = connection.cursor()
    try:
        if command == 'setup':
            setup(cursor, ro)
        elif command == 'seed':
            seed(cursor, '02_seed.sql')
        elif command == 'seed-increment':
            seed(cursor, '03_seed_increment.sql')
        status(cursor, ro)
    finally:
        cursor.close()
        connection.close()


if __name__ == '__main__':
    main()
