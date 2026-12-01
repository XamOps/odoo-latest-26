# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields, models

from .tools import (
    ALLOWED_EXTERNAL_SOURCES, InvalidAttendanceRecord,
    local_to_utc_naive, parse_naive_datetime,
)

MAX_SHIFT = timedelta(hours=24)
MAX_FUTURE = timedelta(days=1)


class AttendanceSyncValidator(models.AbstractModel):
    _name = 'attendance.sync.validator'
    _description = "Attendance Synchronization Validator"

    def _normalize(self, raw, tz_name, provider_code, enforce_date=False):
        """Validate one external row and return a normalized dict (UTC naive datetimes).

        Raises InvalidAttendanceRecord with a human readable reason.
        """
        if not isinstance(raw, dict):
            raise InvalidAttendanceRecord("Row is not an object")

        ext_id = raw.get('external_employee_id')
        ext_id = str(ext_id).strip() if ext_id is not None else ''
        if not ext_id:
            raise InvalidAttendanceRecord("external_employee_id is missing")
        if len(ext_id) > 64:
            raise InvalidAttendanceRecord("external_employee_id is too long")

        source = (raw.get('source') or 'biometric')
        if source not in ALLOWED_EXTERNAL_SOURCES:
            raise InvalidAttendanceRecord("Unsupported source %r" % str(source)[:30])

        local_in = parse_naive_datetime(raw.get('check_in'), 'check_in')
        check_in = local_to_utc_naive(local_in, tz_name)
        check_out = None
        if raw.get('check_out'):
            check_out = local_to_utc_naive(parse_naive_datetime(raw.get('check_out'), 'check_out'), tz_name)
            if check_out < check_in:
                raise InvalidAttendanceRecord("check_out is earlier than check_in")
            if check_out - check_in > MAX_SHIFT:
                raise InvalidAttendanceRecord("Attendance longer than 24 hours")
        if raw.get('attendance_date'):
            attendance_day = parse_naive_datetime('%s 00:00:00' % raw['attendance_date'], 'attendance_date').date()
            if enforce_date and local_in.date() != attendance_day:
                raise InvalidAttendanceRecord(
                    "check_in (%s) is not on the attendance date (%s)" % (local_in.date(), attendance_day))
        if check_in > fields.Datetime.now() + MAX_FUTURE:
            raise InvalidAttendanceRecord("check_in is in the future")

        return {
            'external_employee_id': ext_id,
            'source': source,
            'check_in': check_in,
            'check_out': check_out,
            'external_ref': '%s:%s:%s' % (provider_code, ext_id, check_in.strftime('%Y%m%d%H%M%S')),
        }
