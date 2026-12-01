# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    biometric_id = fields.Char(
        string="Biometric ID", copy=False, index='btree_not_null',
        groups="hr.group_hr_user",
        help="Employee identifier used by the external biometric attendance system.")

    _biometric_id_uniq = models.Constraint(
        'unique (biometric_id)',
        "This Biometric ID is already assigned to another employee.",
    )
