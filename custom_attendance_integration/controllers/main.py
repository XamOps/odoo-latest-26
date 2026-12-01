# -*- coding: utf-8 -*-
"""HTTP layer only: authentication, parameter parsing and serialization.

Business logic lives in the models (dummy dataset, ORM with ACL/record rules).
"""
import logging
from datetime import timedelta

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request

_logger = logging.getLogger(__name__)

MAX_RANGE_DAYS = 92
MAX_LIMIT = 500


def _json(payload, status=200):
    return request.make_json_response(payload, status=status)


def _error(status, message):
    return _json({'success': False, 'error': message}, status=status)


def _parse_range(date_from, date_to, default_days):
    """Return (date_from, date_to) or raise ValueError."""
    end = fields.Date.to_date(date_to) if date_to else fields.Date.today()
    start = fields.Date.to_date(date_from) if date_from else end - timedelta(days=default_days)
    if not start or not end or start > end:
        raise ValueError("Invalid date range")
    if (end - start).days > MAX_RANGE_DAYS:
        raise ValueError("Date range is limited to %d days" % MAX_RANGE_DAYS)
    return start, end


class AttendanceIntegrationController(http.Controller):

    @http.route('/custom_attendance/api/v1/dummy/attendance', type='http', auth='public',
                methods=['GET'], readonly=True)
    def dummy_attendance(self, date_from=None, date_to=None, include_invalid='0', **kwargs):
        """Simulated external biometric API. Requires ``Authorization: Bearer <token>``."""
        header = request.httprequest.headers.get('Authorization', '')
        token = header[7:].strip() if header[:7].lower() == 'bearer ' else ''
        config = request.env['attendance.sync.config']._authenticate_token(token)
        if not config:
            return _error(401, "Invalid or missing token")
        try:
            start, end = _parse_range(date_from, date_to, default_days=7)
        except ValueError as exc:
            return _error(400, str(exc))
        data = request.env['attendance.dummy.dataset'].sudo()._get_feed(
            start, end, include_invalid=include_invalid in ('1', 'true', 'True'))
        return _json({'success': True, 'data': data})

    @http.route('/custom_attendance/api/v1/attendances', type='http', auth='user',
                methods=['GET'], readonly=True)
    def attendances(self, date_from=None, date_to=None, employee_id=None, limit='100', **kwargs):
        """Attendances visible to the logged-in user. Access is enforced by the ORM
        (ir.model.access + record rules), so an employee only ever gets their own rows
        whatever ``employee_id`` is passed."""
        try:
            start, end = _parse_range(date_from, date_to, default_days=30)
            limit = max(1, min(int(limit), MAX_LIMIT))
            employee = int(employee_id) if employee_id else None
        except ValueError as exc:
            return _error(400, str(exc))
        domain = [('check_in', '>=', fields.Datetime.to_string(start)),
                  ('check_in', '<', fields.Datetime.to_string(end + timedelta(days=1)))]
        if employee:
            domain.append(('employee_id', '=', employee))
        try:
            records = request.env['hr.attendance'].search(domain, order='check_in desc', limit=limit)
            data = [{
                'id': att.id,
                'employee_id': att.employee_id.id,
                'employee_name': att.employee_id.name,
                'check_in': fields.Datetime.to_string(att.check_in),
                'check_out': fields.Datetime.to_string(att.check_out) if att.check_out else None,
                'worked_hours': att.worked_hours,
                'source': att.attendance_source,
                'status': att.attendance_status,
            } for att in records]
        except AccessError:
            return _error(403, "Access denied")
        return _json({'success': True, 'data': data})
