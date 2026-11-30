# -*- coding: utf-8 -*-
import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Fields only the synchronization (sudo) may set; they identify synced records.
SYNC_ONLY_FIELDS = {'attendance_source', 'external_ref', 'sync_log_id'}
# Fields a synced record must not change except by "Officer: all attendances" and above.
SYNCED_SOURCES = ('biometric', 'api')
CORRECTION_FIELDS = {'employee_id', 'check_in', 'check_out'}


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    attendance_source = fields.Selection(
        selection=[('manual', "Manual"), ('biometric', "Biometric"), ('api', "API")],
        string="Source", default='manual', readonly=True, index=True, copy=False,
        help="Not required at database level on purpose: attendances created while this module is not "
             "loaded (e.g. during an hr_attendance upgrade) have no source and are treated as manual.")
    external_ref = fields.Char(
        string="External Reference", readonly=True, copy=False, index=True,
        help="Unique key of the record in the external system: <provider>:<biometric id>:<check-in UTC>.")
    sync_log_id = fields.Many2one(
        'attendance.sync.log', string="Synchronization", readonly=True,
        copy=False, ondelete='set null', index='btree_not_null')
    attendance_status = fields.Selection(
        selection=[
            ('on_time', "On Time"),
            ('late', "Late Arrival"),
            ('early', "Early Departure"),
            ('late_early', "Late & Early Departure"),
            ('incomplete', "No Check-Out"),
        ],
        string="Status", compute='_compute_attendance_status', store=True)

    _external_ref_uniq = models.Constraint(
        'unique (external_ref)',
        "An attendance with this external reference already exists.",
    )

    @api.depends(
        'check_in', 'check_out', 'employee_id.tz',
        'employee_id.company_id.attendance_shift_start',
        'employee_id.company_id.attendance_shift_end',
        'employee_id.company_id.attendance_late_grace')
    def _compute_attendance_status(self):
        for attendance in self:
            if not attendance.check_in:
                attendance.attendance_status = False
                continue
            if not attendance.check_out:
                attendance.attendance_status = 'incomplete'
                continue
            employee = attendance.employee_id
            company = employee.company_id or self.env.company
            tz = pytz.timezone(employee.tz or 'UTC')
            local_in = pytz.utc.localize(attendance.check_in).astimezone(tz)
            local_out = pytz.utc.localize(attendance.check_out).astimezone(tz)
            grace = (company.attendance_late_grace or 0) / 60.0
            in_hour = local_in.hour + local_in.minute / 60.0
            out_hour = local_out.hour + local_out.minute / 60.0
            late = in_hour > company.attendance_shift_start + grace
            # an overnight shift (check-out on a later day) is never an early departure
            early = (local_out.date() == local_in.date()
                     and out_hour < company.attendance_shift_end - grace)
            attendance.attendance_status = (
                'late_early' if late and early else 'late' if late else 'early' if early else 'on_time')

    # ------------------------------------------------------------------
    # Backend enforcement (not only UI): synced records are protected
    # ------------------------------------------------------------------
    def _is_attendance_hr_manager(self):
        return self.env.su or self.env.user.has_group('hr_attendance.group_hr_attendance_user')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                if vals.get('attendance_source') in SYNCED_SOURCES or vals.get('external_ref') or vals.get('sync_log_id'):
                    raise AccessError(_("Only the synchronization can create biometric or API attendances."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if SYNC_ONLY_FIELDS & set(vals):
                raise AccessError(_("The attendance source and external reference cannot be modified."))
            if CORRECTION_FIELDS & set(vals) and not self._is_attendance_hr_manager() \
                    and any(a.attendance_source in SYNCED_SOURCES for a in self):
                raise AccessError(_("Biometric attendances can only be corrected by an HR attendance manager."))
        return super().write(vals)

    def unlink(self):
        if not self._is_attendance_hr_manager() and any(a.attendance_source in SYNCED_SOURCES for a in self):
            raise AccessError(_("Biometric attendances can only be deleted by an HR attendance manager."))
        return super().unlink()
