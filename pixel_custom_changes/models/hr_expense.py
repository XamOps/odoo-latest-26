# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import AccessError


class HrExpense(models.Model):
    _inherit = 'hr.expense'

    def action_approve(self):
        for rec in self:
            if rec.manager_id.id != self.env.user.id:
                raise AccessError(
                    _("You do not have access to approve this expense!"))
        return super().action_approve()

    def action_post(self):
        for rec in self:
            if rec.employee_id.hr_responsible_id.id != self.env.user.id:
                raise AccessError(
                    _("You do not have access to approve this expense!"))
        return super().action_post()
