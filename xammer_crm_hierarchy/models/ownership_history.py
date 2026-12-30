# -*- coding: utf-8 -*-
from odoo import fields, models


class CrmLeadOwnerHistory(models.Model):
    _name = 'crm.lead.owner.history'
    _description = 'Lead Ownership History'
    _order = 'date desc, id desc'

    lead_id = fields.Many2one('crm.lead', string='Lead', index=True, ondelete='set null', readonly=True)
    lead_name = fields.Char(string='Lead Name', readonly=True)
    previous_user_id = fields.Many2one('res.users', string='Previous Salesperson', readonly=True)
    new_user_id = fields.Many2one('res.users', string='New Salesperson', readonly=True)
    previous_team_id = fields.Many2one('crm.team', string='Previous Team', readonly=True)
    new_team_id = fields.Many2one('crm.team', string='New Team', readonly=True)
    changed_by_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    reason = fields.Text(string='Reason for Transfer', readonly=True)


class ResPartnerOwnerHistory(models.Model):
    _name = 'res.partner.owner.history'
    _description = 'Customer Relationship Ownership History'
    _order = 'date desc, id desc'

    partner_id = fields.Many2one('res.partner', string='Customer', index=True, ondelete='set null', readonly=True)
    partner_name = fields.Char(readonly=True)
    previous_user_id = fields.Many2one('res.users', string='Previous Owner', readonly=True)
    new_user_id = fields.Many2one('res.users', string='New Owner', readonly=True)
    changed_by_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    reason = fields.Text(string='Reason for Transfer', readonly=True)
