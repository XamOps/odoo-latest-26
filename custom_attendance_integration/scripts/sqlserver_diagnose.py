#!/usr/bin/env python3
"""Standalone, read-only SQL Server diagnostic for custom_attendance_integration. Odoo is not needed.

Reads the SQL_SERVER_* environment variables (see ../.env.example), then checks configuration, DNS, TCP,
ODBC driver, login, database, table, columns and permissions. Only SELECT statements are executed.
Works on macOS and Linux. Exit code 0 = all checks passed (warnings allowed), 1 = a check failed.

    set -a; . /path/to/attendance-sql.env; set +a      # load variables into this shell only
    python3 scripts/sqlserver_diagnose.py [--table dbo.attendanceLogs]
"""
import argparse
import importlib.util
import os
import sys
from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent / 'services' / 'sql_server_client.py'


def load_client():
    spec = importlib.util.spec_from_file_location('attendance_sql_server_client', CLIENT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module     # required by dataclasses
    spec.loader.exec_module(module)
    return module


def main():
    client = load_client()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--table', default=os.environ.get(client.ENV_TABLE) or 'attendanceLogs',
                        help="table to check (default: $%s or attendanceLogs)" % client.ENV_TABLE)
    args = parser.parse_args()
    try:
        settings = client.settings_from_env(os.environ)
    except client.SqlServerError as exc:
        print("[FAILED] configuration: %s" % exc)
        return 1
    steps = client.diagnose(settings, table=args.table)
    print(client.format_report(steps))
    status, message = client.summary(steps)
    print("\nResult: %s - %s" % (status.upper(), message))
    return 1 if status == client.FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
