# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import AccessError, UserError

GROUP_ALL = 'sales_team.group_sale_salesman_all_leads'
GROUP_TL = 'xammer_crm_hierarchy.group_crm_team_leader'
GROUP_SM = 'xammer_crm_hierarchy.group_crm_sales_manager'


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # Team members must be able to comment on a teammate's lead (read-only for them).
    _mail_post_access = 'read'

    # ------------------------------------------------------------------
    # Scope helpers
    # ------------------------------------------------------------------
    @api.model
    def _xammer_member_teams(self):
        """Teams the current user leads or is an active member of."""
        uid = self.env.uid
        return self.env['crm.team'].sudo().search([
            '|', ('user_id', '=', uid),
            ('crm_team_member_ids', 'any', [('user_id', '=', uid), ('active', '=', True)]),
        ])

    @api.model
    def _xammer_reassign_scope(self):
        """Teams in which the current user may change owner/team of leads.

        Returns None when unrestricted (Head of Sales, CRM Administrator, superuser),
        otherwise a (possibly empty) crm.team recordset.
        """
        user = self.env.user
        if self.env.su or user.has_group(GROUP_ALL):
            return None
        Team = self.env['crm.team'].sudo()
        teams = Team
        if user.has_group(GROUP_TL):
            teams |= Team.search([('user_id', '=', user.id)])
        if user.has_group(GROUP_SM):
            teams |= Team.search([('sales_manager_id', '=', user.id)])
        return teams

    @api.model
    def _xammer_check_new_owner(self, user_id):
        if user_id and not self.env['res.users'].sudo().browse(user_id).active:
            raise UserError(_("Leads cannot be assigned to an archived user."))

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _xammer_check_ownership_change(self, vals):
        if self.env.su:
            return
        has_user, has_team = 'user_id' in vals, 'team_id' in vals
        new_user = (vals.get('user_id') or False) if has_user else False
        new_team = (vals.get('team_id') or False) if has_team else False
        if new_user:
            self._xammer_check_new_owner(new_user)
        scope = self._xammer_reassign_scope()
        if scope is None:
            return
        member_teams = self._xammer_member_teams()
        for lead in self:
            changes_user = has_user and new_user != lead.user_id.id
            changes_team = has_team and new_team != lead.team_id.id
            if not (changes_user or changes_team):
                continue
            authorized = bool(lead.team_id) and lead.team_id in scope and \
                (not changes_team or bool(new_team and new_team in scope.ids))
            # A salesperson may pick up an unassigned lead of their own team.
            claim = bool(changes_user and new_user == self.env.uid and not lead.user_id
                         and (not lead.team_id or lead.team_id in member_teams)
                         and (not changes_team or (new_team and new_team in member_teams.ids)))
            if not (authorized or claim):
                raise AccessError(_(
                    "You are not allowed to change the salesperson or sales team of lead '%(lead)s'. "
                    "Ask your Team Leader or Sales Manager.", lead=lead.display_name))

    # ------------------------------------------------------------------
    # ORM overrides
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            scope = False
            for vals in vals_list:
                new_user = vals.get('user_id')
                if not new_user or new_user == self.env.uid:
                    continue
                self._xammer_check_new_owner(new_user)
                if scope is False:
                    scope = self._xammer_reassign_scope()
                if scope is not None and not (vals.get('team_id') and vals['team_id'] in scope.ids):
                    raise AccessError(_("You are not allowed to create a lead assigned to another salesperson."))
        return super().create(vals_list)

    def write(self, vals):
        if 'user_id' not in vals and 'team_id' not in vals:
            return super().write(vals)
        self._xammer_check_ownership_change(vals)
        before = {lead.id: (lead.user_id, lead.team_id) for lead in self}
        result = super().write(vals)
        history = []
        reason = self.env.context.get('xammer_transfer_reason')
        for lead in self:
            old_user, old_team = before[lead.id]
            if old_user != lead.user_id or old_team != lead.team_id:
                history.append({
                    'lead_id': lead.id,
                    'lead_name': lead.name,
                    'previous_user_id': old_user.id,
                    'new_user_id': lead.user_id.id,
                    'previous_team_id': old_team.id,
                    'new_team_id': lead.team_id.id,
                    'changed_by_id': self.env.uid,
                    'reason': reason,
                })
        if history:
            self.env['crm.lead.owner.history'].sudo().create(history)
        return result
