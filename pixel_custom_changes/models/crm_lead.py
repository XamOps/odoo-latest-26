# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .rocketreach_service import RocketReachNotFound


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    def get_recurring_plan(self):
        plan  = self.env.ref('crm.crm_recurring_plan_monthly')
        if plan:
            return plan.id
        return False

    recurring_plan = fields.Many2one('crm.recurring.plan', default=get_recurring_plan)

    linkedin_url = fields.Char(string="LinkedIn Profile", tracking=False)

    def action_rocketreach_fetch(self):
        """Open the RocketReach review wizard for this lead (the Fetch button)."""
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_salesman'):
            raise AccessError(_("You are not allowed to use RocketReach Fetch."))
        self.check_access('write')
        wizard = self.env['crm.lead.rocketreach.wizard'].create({'lead_id': self.id})
        try:
            return wizard.action_start()
        except UserError as e:
            # Messages raised by the service are written for CRM users.
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _("RocketReach"),
                    'message': e.args[0],
                    'type': 'warning' if isinstance(e, RocketReachNotFound) else 'danger',
                    'sticky': False,
                },
            }
