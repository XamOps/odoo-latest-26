# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    sales_manager_id = fields.Many2one(
        'res.users', string='Sales Manager', domain=[('share', '=', False)],
        index=True, check_company=True,
        help="Manages this team. A Sales Manager can manage several teams. "
             "The Team Leader stays in the standard 'Team Leader' field.")
    sales_head_id = fields.Many2one(
        'res.users', string='Head of Sales', domain=[('share', '=', False)],
        index=True, check_company=True,
        help="Immediate manager of the Sales Manager of this team.")
    xammer_permission_ids = fields.One2many(
        'xammer.crm.permission', 'team_id', string='Permission Overrides', readonly=True)

    @api.constrains('user_id', 'sales_manager_id', 'sales_head_id', 'crm_team_member_ids')
    def _check_hierarchy(self):
        """One person cannot hold two levels of a team, and reporting lines cannot be circular."""
        for team in self:
            users = [u.id for u in (team.user_id, team.sales_manager_id, team.sales_head_id) if u]
            if len(users) != len(set(users)):
                raise ValidationError(_(
                    "Team '%s': the Team Leader, Sales Manager and Head of Sales must be different users.",
                    team.name))
            members = team.crm_team_member_ids.filtered('active').user_id
            if team.sales_manager_id and team.sales_manager_id in members:
                raise ValidationError(_(
                    "Team '%s': the Sales Manager cannot also be a member of the team they manage.",
                    team.name))
            if team.user_id and team.sales_manager_id and self.search_count([
                    ('user_id', '=', team.sales_manager_id.id),
                    ('sales_manager_id', '=', team.user_id.id)]):
                raise ValidationError(_(
                    "Team '%s': circular reporting. %s leads a team managed by %s, who is managed by them.",
                    team.name, team.sales_manager_id.name, team.user_id.name))

    # Hierarchy changes recalculate everyone's effective access
    @api.model_create_multi
    def create(self, vals_list):
        teams = super().create(vals_list)
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return teams

    def write(self, vals):
        result = super().write(vals)
        if {'user_id', 'sales_manager_id', 'sales_head_id', 'active', 'crm_team_member_ids',
                'member_ids', 'company_id'} & set(vals):
            self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result

    def unlink(self):
        result = super().unlink()
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result


class CrmTeamMember(models.Model):
    _inherit = 'crm.team.member'

    @api.model_create_multi
    def create(self, vals_list):
        members = super().create(vals_list)
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return members

    def write(self, vals):
        result = super().write(vals)
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result

    def unlink(self):
        result = super().unlink()
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result
