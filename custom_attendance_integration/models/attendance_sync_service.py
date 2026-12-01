# -*- coding: utf-8 -*-
import json
import logging
from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import Command, fields, models
from odoo.exceptions import UserError

from .tools import InvalidAttendanceRecord

_logger = logging.getLogger(__name__)

MAX_LOG_LINES = 500
MAX_PAYLOAD_CHARS = 1000


class AttendanceSyncService(models.AbstractModel):
    """Orchestrates provider -> validator -> mapper -> hr.attendance.

    Every method is private (underscore) so it cannot be called over RPC;
    callers (config actions, cron) enforce authorization first.
    """
    _name = 'attendance.sync.service'
    _description = "Attendance Synchronization Service"

    def _run_sync(self, config, trigger='manual', date_from=None, date_to=None):
        config = config.sudo()
        config.ensure_one()
        date_to = date_to or fields.Date.today()
        date_from = date_from or date_to - timedelta(days=max(config.lookback_days, 0))
        log = self.env['attendance.sync.log'].sudo().create({
            'config_id': config.id,
            'trigger': trigger,
            'user_id': self.env.uid,
            'date_from': date_from,
            'date_to': date_to,
        })
        counters = dict(received=0, created=0, updated=0, skipped=0, failed=0)
        lines = []

        def reject(kind, raw, message):
            counters['failed'] += 1
            if len(lines) < MAX_LOG_LINES:
                ext_id = raw.get('external_employee_id') if isinstance(raw, dict) else False
                lines.append(Command.create({
                    'kind': kind,
                    'external_employee_id': str(ext_id)[:64] if ext_id else False,
                    'message': message,
                    'payload': json.dumps(raw, default=str)[:MAX_PAYLOAD_CHARS],
                }))

        try:
            raw_rows, watermark, ignored = config._get_provider()._fetch_batch(config, date_from, date_to)
        except Exception as exc:  # provider failures must never break the caller
            _logger.exception("Attendance sync %s: provider failed", config.code)
            self._finish(log, config, 'failed', counters, lines, message=str(exc))
            return log

        counters['received'] = len(raw_rows)
        counters['skipped'] += ignored
        try:
            self._process(config, log, raw_rows, counters, reject)
        except Exception as exc:  # unexpected programming/data error: report, don't crash
            _logger.exception("Attendance sync %s: processing failed", config.code)
            self._finish(log, config, 'failed', counters, lines, message=str(exc))
            return log

        if counters['failed'] == 0:
            state = 'success'
        elif counters['failed'] >= counters['received']:
            state = 'failed'
        else:
            state = 'partial'
        # Advance the incremental watermark only when something was usable; if every
        # row was rejected (e.g. no employee mapped yet) the next run retries them.
        if watermark and state != 'failed' and watermark > config.last_source_id:
            config.last_source_id = watermark
        self._finish(log, config, state, counters, lines)
        return log

    def _process(self, config, log, raw_rows, counters, reject):
        validator = self.env['attendance.sync.validator']
        valid = []
        for raw in raw_rows:
            try:
                valid.append((raw, validator._normalize(
                    raw, config.timezone, config.code, config.enforce_attendance_date)))
            except InvalidAttendanceRecord as exc:
                reject('invalid', raw, str(exc))

        employees = self.env['attendance.sync.mapper']._map_employees(
            config, {row['external_employee_id'] for _raw, row in valid})
        ready = []
        for raw, row in valid:
            employee = employees.get(row['external_employee_id'])
            if not employee:
                reject('unmapped', raw, "No employee has this Biometric ID.")
            elif not employee.active:
                reject('unmapped', raw, "The mapped employee is archived.")
            else:
                row['employee'] = employee
                ready.append((raw, row))
        ready.sort(key=lambda item: (item[1]['employee'].id, item[1]['check_in']))

        Attendance = self.env['hr.attendance'].sudo().with_context(tracking_disable=True)
        existing = {
            att.external_ref: att for att in Attendance.search(
                [('external_ref', 'in', [row['external_ref'] for _raw, row in ready])])
        }
        seen = set()
        for raw, row in ready:
            ref = row['external_ref']
            if ref in seen:
                counters['skipped'] += 1
                continue
            seen.add(ref)
            employee = row['employee']
            attendance = existing.get(ref)
            if not attendance:
                attendance = Attendance.search(
                    [('employee_id', '=', employee.id), ('check_in', '=', row['check_in'])], limit=1)
            try:
                with self.env.cr.savepoint():
                    if not attendance:
                        Attendance.create({
                            'employee_id': employee.id,
                            'check_in': row['check_in'],
                            'check_out': row['check_out'],
                            'attendance_source': row['source'],
                            'external_ref': ref,
                            'sync_log_id': log.id,
                            'in_mode': 'technical',
                            'out_mode': 'technical',
                        })
                        counters['created'] += 1
                    elif attendance.external_ref == ref and not attendance.check_out and row['check_out']:
                        # the open record we created earlier is now complete
                        attendance.write({'check_out': row['check_out']})
                        attendance.out_mode = 'technical'
                        counters['updated'] += 1
                    else:
                        # already synchronized, or a record we do not own (never overwrite corrections)
                        counters['skipped'] += 1
            except (UserError, IntegrityError) as exc:
                reject('error', raw, str(exc))

    def _finish(self, log, config, state, counters, lines, message=False):
        now = fields.Datetime.now()
        log.write({
            'state': state,
            'end_date': now,
            'received_count': counters['received'],
            'created_count': counters['created'],
            'updated_count': counters['updated'],
            'skipped_count': counters['skipped'],
            'failed_count': counters['failed'],
            'message': message,
            'line_ids': lines,
        })
        config.write({'last_sync_date': now, 'last_sync_state': state})
        _logger.info(
            "Attendance sync %s finished: %s (received=%d created=%d updated=%d skipped=%d failed=%d)",
            config.code, state, counters['received'], counters['created'],
            counters['updated'], counters['skipped'], counters['failed'])
