# -*- coding: utf-8 -*-
"""Read-only provider for the biometric SQL Server (table ``attendanceLogs``).

Source semantics (derived from the real data, not assumed):

* One row per employee per day (a daily summary, not raw punches).
* ``AttendanceLogId`` is unique and increases with the day -> incremental watermark.
* ``EmployeeId`` is the device employee id -> ``hr.employee.biometric_id``.
* ``InTime`` / ``OutTime`` (text) are the first / last punch of the day. They are
  imported as-is: no pairing is done because the in/out labels inside
  ``PunchRecords`` are unreliable.
* ``1900-01-01 00:00:00`` (or NULL) means "no punch" (weekly off, absent, holiday).
* The current day is still being recomputed by the source, so only days strictly
  before today (in the provider timezone) are read.

Only SELECT statements are issued. Connection handling lives in
``services/sql_server_client.py`` (no Odoo import, no PostgreSQL access); ``pyodbc`` is
imported lazily so the addon (and the dummy provider) keeps working without it.
"""
import logging
import os
from datetime import datetime, time

import pytz

from odoo import _, fields, models
from odoo.exceptions import UserError

from ..services import sql_server_client as client

_logger = logging.getLogger(__name__)

SOURCE_NO_PUNCH_PREFIX = '1900-01-01'
COLUMNS = client.ATTENDANCE_LOG_COLUMNS
# Odoo field -> environment variable that overrides it (the password has no field: environment only)
ENV_NAMES = {
    'sql_host': client.ENV_HOST,
    'sql_port': client.ENV_PORT,
    'sql_database': client.ENV_DATABASE,
    'sql_username': client.ENV_USERNAME,
    'sql_driver': client.ENV_DRIVER,
    'sql_encrypt': client.ENV_ENCRYPT,
    'sql_trust_certificate': client.ENV_TRUST_CERTIFICATE,
    'sql_connect_timeout': client.ENV_CONNECT_TIMEOUT,
    'sql_query_timeout': client.ENV_QUERY_TIMEOUT,
}
PASSWORD_ENV = client.ENV_PASSWORD


class AttendanceProviderSqlServer(models.AbstractModel):
    _name = 'attendance.provider.sqlserver'
    _inherit = 'attendance.provider.base'
    _description = "SQL Server Attendance Provider (read-only)"

    # ------------------------------------------------------------------
    # Settings: SQL_SERVER_* environment variables override the provider fields
    # ------------------------------------------------------------------
    def _settings(self, config):
        try:
            return client.settings_from_env(
                os.environ,
                host=(config.sql_host or '').strip(),
                port=config.sql_port,
                database=config.sql_database or '',
                username=config.sql_username or '',
                driver=config.sql_driver or client.DEFAULT_DRIVER,
                encrypt=bool(config.sql_encrypt),
                trust_certificate=bool(config.sql_trust_certificate),
                connect_timeout=config.sql_connect_timeout,
                query_timeout=config.sql_query_timeout,
            )
        except client.SqlServerError as exc:
            raise UserError(str(exc)) from None

    def _build_connection_string(self, config):
        try:
            return client.connection_string(self._settings(config))
        except client.SqlServerError as exc:
            raise UserError(str(exc)) from None

    def _quoted_table(self, config):
        try:
            return client.quoted_table(config.sql_table)
        except client.SqlServerError as exc:
            raise UserError(str(exc)) from None

    def _describe(self, config):
        settings = self._settings(config)
        return "%s/%s" % (settings.host or '-', settings.database or '-')

    # ------------------------------------------------------------------
    # Connection (separate from Odoo's PostgreSQL connection; patched in tests)
    # ------------------------------------------------------------------
    def _connect(self, config):
        settings = self._settings(config)
        try:
            return client.open_connection(settings)
        except client.SqlServerError as exc:   # message already free of secrets
            _logger.warning("SQL Server connection to %s failed: %s", self._describe(config), exc)
            raise UserError(_("Could not connect to SQL Server %(target)s: %(error)s",
                              target=self._describe(config), error=str(exc))) from None

    def _diagnose(self, config):
        """Read-only step-by-step check (configuration, DNS, TCP, driver, login, database, table, columns, rights)."""
        try:
            settings = self._settings(config)
        except UserError as exc:
            return [{'step': 'configuration', 'status': client.FAIL, 'detail': str(exc)}]
        steps = client.diagnose(settings, table=config.sql_table or '', required_columns=COLUMNS)
        status, message = client.summary(steps)
        _logger.info("SQL Server diagnostic for provider %s: %s - %s", config.code, status, message)
        return steps

    # ------------------------------------------------------------------
    # Provider contract
    # ------------------------------------------------------------------
    @staticmethod
    def _clean_timestamp(value):
        if value is None:
            return None
        if isinstance(value, datetime):
            value = value.strftime('%Y-%m-%d %H:%M:%S')
        value = str(value).strip()
        if not value or value.startswith(SOURCE_NO_PUNCH_PREFIX):
            return None
        return value

    def _fetch_batch(self, config, date_from, date_to):
        """Rows newer than the watermark (first run: from ``date_from``), days before today only."""
        tz = pytz.timezone(config.timezone or 'UTC')
        today = datetime.combine(datetime.now(tz).date(), time.min)
        where, params = ['[AttendanceDate] < ?'], [today]
        if config.last_source_id:
            where.append('[AttendanceLogId] > ?')
            params.append(config.last_source_id)
        else:
            where.append('[AttendanceDate] >= ?')
            params.append(datetime.combine(date_from, time.min))
        query = "SELECT TOP (%d) %s FROM %s WHERE %s ORDER BY [AttendanceLogId]" % (
            max(int(config.sql_batch_size), 1),
            ', '.join('[%s]' % column for column in COLUMNS),
            self._quoted_table(config),
            ' AND '.join(where))

        settings = self._settings(config)
        connection = self._connect(config)
        source_cursor = None
        try:
            source_cursor = connection.cursor()
            source_cursor.execute(query, *params)
            source_rows = source_cursor.fetchall()
        except UserError:
            raise
        except Exception as exc:
            message = client.explain(exc, settings) if getattr(exc, 'args', None) and len(exc.args) > 1 \
                else client.sanitize(exc, settings)
            _logger.warning("SQL Server query on %s failed: %s", self._describe(config), message)
            raise UserError(_("The attendance query failed: %s", message)) from None
        finally:
            if source_cursor is not None:
                source_cursor.close()
            connection.close()

        rows, ignored, watermark = [], 0, None
        for source in source_rows:
            watermark = max(watermark or 0, source.AttendanceLogId)
            check_in = self._clean_timestamp(source.InTime)
            check_out = self._clean_timestamp(source.OutTime)
            if not check_in and not check_out:
                ignored += 1  # weekly off, absent, holiday or leave: no punch at all
                continue
            attendance_date = source.AttendanceDate
            rows.append({
                'external_employee_id': str(source.EmployeeId),
                'employee_name': False,
                'attendance_date': (attendance_date.strftime('%Y-%m-%d')
                                    if isinstance(attendance_date, datetime) else str(attendance_date)[:10]),
                'check_in': check_in,
                'check_out': check_out,
                'source': 'biometric',
                'source_record_id': source.AttendanceLogId,
                'in_device': source.InDeviceId,
                'out_device': source.OutDeviceId,
            })
        _logger.info("SQL Server %s: %d source rows, %d attendance rows, %d ignored, watermark %s",
                     self._describe(config), len(source_rows), len(rows), ignored, watermark)
        return rows, watermark, ignored

    def _fetch_records(self, config, date_from, date_to):
        return self._fetch_batch(config, date_from, date_to)[0]
