# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from .res_users import ROLE_SELECTION


class XammerAuditProtected(models.AbstractModel):
    """History records are append-only: only the system (install/uninstall) may alter them."""
    _name = 'xammer.audit.protected'
    _description = 'Append-only audit record'

    def write(self, vals):
        if not self.env.su:
            raise AccessError(_("Audit and history records cannot be modified."))
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            raise AccessError(_("Audit and history records cannot be deleted."))
        return super().unlink()


class CrmLeadOwnerHistory(models.Model):
    _name = 'crm.lead.owner.history'
    _inherit = ['xammer.audit.protected']
    _description = 'Lead Ownership History'
    _order = 'date desc, id desc'

    lead_id = fields.Many2one('crm.lead', string='Lead', index=True, ondelete='set null', readonly=True)
    lead_name = fields.Char(string='Lead Name', readonly=True)
    previous_user_id = fields.Many2one('res.users', string='Previous Salesperson', readonly=True)
    new_user_id = fields.Many2one('res.users', string='New Salesperson', readonly=True)
    previous_team_id = fields.Many2one('crm.team', string='Previous Team', readonly=True)
    new_team_id = fields.Many2one('crm.team', string='New Team', readonly=True)
    changed_by_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    changed_by_role = fields.Selection(ROLE_SELECTION, string='Role of Changer', readonly=True)
    date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    reason = fields.Text(string='Reason for Transfer', readonly=True)


class ResPartnerOwnerHistory(models.Model):
    _name = 'res.partner.owner.history'
    _inherit = ['xammer.audit.protected']
    _description = 'Customer Relationship Ownership History'
    _order = 'date desc, id desc'

    partner_id = fields.Many2one('res.partner', string='Customer', index=True, ondelete='set null', readonly=True)
    partner_name = fields.Char(readonly=True)
    previous_user_id = fields.Many2one('res.users', string='Previous Owner', readonly=True)
    new_user_id = fields.Many2one('res.users', string='New Owner', readonly=True)
    changed_by_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    changed_by_role = fields.Selection(ROLE_SELECTION, string='Role of Changer', readonly=True)
    date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    reason = fields.Text(string='Reason for Transfer', readonly=True)
