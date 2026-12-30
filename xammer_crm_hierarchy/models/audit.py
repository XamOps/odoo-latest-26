# -*- coding: utf-8 -*-
from odoo import fields, models

from .res_users import ROLE_SELECTION


class CrmLeadAuditLog(models.Model):
    _name = 'crm.lead.audit.log'
    _inherit = ['xammer.audit.protected']
    _description = 'Lead Audit Log'
    _order = 'date desc, id desc'

    lead_id = fields.Many2one('crm.lead', string='Lead', index=True, ondelete='set null', readonly=True)
    lead_name = fields.Char(string='Lead Name', readonly=True)
    team_id = fields.Many2one('crm.team', string='Team', readonly=True, index=True,
                              help="Sales team of the lead when the change happened.")
    operation = fields.Selection([
        ('create', 'Creation'),
        ('write', 'Modification'),
        ('reassign', 'Reassignment'),
        ('activity', 'Activity'),
        ('delete', 'Deletion'),
    ], required=True, readonly=True)
    field_name = fields.Char(string='Field / Item', readonly=True)
    previous_value = fields.Char(readonly=True)
    new_value = fields.Char(readonly=True)
    user_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    user_role = fields.Selection(ROLE_SELECTION, string='Role at Change Time', readonly=True)
    manager_override = fields.Boolean(
        readonly=True, help="The change was made by someone other than the lead's owner.")
    date = fields.Datetime(default=fields.Datetime.now, readonly=True, index=True)
    reason = fields.Text(readonly=True)
