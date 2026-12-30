# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def _xammer_can_transfer(self):
        """May the current user take a customer relationship away from its current owner?"""
        scope = self.env['crm.lead']._xammer_reassign_scope()
        if scope is None:
            return True
        if not self.env.user.has_group('xammer_crm_hierarchy.group_crm_team_leader'):
            return False
        return all(not partner.team_id or partner.team_id in scope for partner in self)

    def write(self, vals):
        if 'user_id' not in vals or self.env.su:
            return super().write(vals)
        new_user = vals['user_id'] or False
        changing = self.filtered(lambda p: p.user_id.id != new_user)
        owned = changing.filtered('user_id')
        if owned and not owned._xammer_can_transfer():
            raise AccessError(_(
                "The relationship of customer(s) %(names)s belongs to another salesperson. "
                "Only a Team Leader, Sales Manager or Head of Sales can transfer it.",
                names=', '.join(owned.mapped('display_name'))))
        before = {partner.id: partner.user_id for partner in changing}
        result = super().write(vals)
        self.env['res.partner.owner.history'].sudo().create([{
            'partner_id': partner.id,
            'partner_name': partner.display_name,
            'previous_user_id': before[partner.id].id,
            'new_user_id': partner.user_id.id,
            'changed_by_id': self.env.uid,
            'reason': self.env.context.get('xammer_transfer_reason'),
        } for partner in changing if before[partner.id] != partner.user_id])
        return result
