# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    attendance_shift_start = fields.Float(
        string="Shift Start", default=9.0,
        help="Local start of the working day, used to flag late arrivals.")
    attendance_shift_end = fields.Float(
        string="Shift End", default=18.0,
        help="Local end of the working day, used to flag early departures.")
    attendance_late_grace = fields.Integer(
        string="Grace Period (minutes)", default=15,
        help="Tolerance applied to both shift start and shift end.")
