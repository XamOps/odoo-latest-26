# -*- coding: utf-8 -*-
from odoo import api, fields, models


class CrmLeadTransferWizard(models.TransientModel):
    _name = 'crm.lead.transfer.wizard'
    _description = 'Transfer Leads'

    lead_ids = fields.Many2many('crm.lead', string='Leads', required=True)
    user_id = fields.Many2one(
        'res.users', string='New Salesperson', domain=[('share', '=', False)],
        help="Leave empty to return the leads to the team queue (unassigned).")
    team_id = fields.Many2one('crm.team', string='New Team', help="Leave empty to keep the current team.")
    reason = fields.Text(string='Reason for Transfer', required=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('active_model') == 'crm.lead' and self.env.context.get('active_ids'):
            res['lead_ids'] = [(6, 0, self.env.context['active_ids'])]
        return res

    def action_transfer(self):
        self.ensure_one()
        vals = {'user_id': self.user_id.id or False}
        if self.team_id:
            vals['team_id'] = self.team_id.id
        # Authority is validated by crm.lead.write, with the requesting user's rights.
        self.lead_ids.with_context(xammer_transfer_reason=self.reason).write(vals)
        return {'type': 'ir.actions.act_window_close'}
