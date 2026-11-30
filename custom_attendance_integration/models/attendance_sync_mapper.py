# -*- coding: utf-8 -*-
from odoo import models


class AttendanceSyncMapper(models.AbstractModel):
    _name = 'attendance.sync.mapper'
    _description = "Attendance Employee Mapper"

    def _map_employees(self, config, external_ids):
        """Return ``{biometric_id: hr.employee}`` (archived employees included, to report them)."""
        if not external_ids:
            return {}
        employees = self.env['hr.employee'].sudo().with_context(active_test=False).search([
            ('biometric_id', 'in', list(external_ids)),
            ('company_id', '=', config.company_id.id),
        ])
        return {employee.biometric_id: employee for employee in employees}
