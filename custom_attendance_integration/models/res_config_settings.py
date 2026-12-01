# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    attendance_shift_start = fields.Float(
        related='company_id.attendance_shift_start', readonly=False)
    attendance_shift_end = fields.Float(
        related='company_id.attendance_shift_end', readonly=False)
    attendance_late_grace = fields.Integer(
        related='company_id.attendance_late_grace', readonly=False)
