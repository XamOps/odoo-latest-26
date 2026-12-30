# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api, models

ROLE_SELECTION = [
    ('system', 'System'),
    ('head', 'Head of Sales'),
    ('manager', 'Sales Manager'),
    ('leader', 'Team Leader'),
    ('crm_admin', 'CRM Administrator'),
    ('salesperson', 'Salesperson'),
    ('other', 'Other'),
]

# groups that trigger a rebuild of the effective access when a user gains or loses them
_WATCHED_FIELDS = {'group_ids', 'active'}


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _xammer_hierarchy_role(self):
        """Highest hierarchy level of the user, evaluated from the current group membership."""
        self.ensure_one()
        if self.id == SUPERUSER_ID:
            return 'system'
        for role, group in (
            ('head', 'xammer_crm_hierarchy.group_crm_head_of_sales'),
            ('manager', 'xammer_crm_hierarchy.group_crm_sales_manager'),
            ('leader', 'xammer_crm_hierarchy.group_crm_team_leader'),
            ('crm_admin', 'sales_team.group_sale_manager'),
            ('salesperson', 'sales_team.group_sale_salesman'),
        ):
            if self.has_group(group):
                return role
        return 'other'

    def _xammer_config_role(self):
        """Configurable role of the user (employee / leader / manager).

        None for users whose lead access is not governed by the permission matrix:
        Head of Sales, CRM Administrators, Super Administrators and non-sales users.
        """
        self.ensure_one()
        role = self._xammer_hierarchy_role()
        return {'salesperson': 'employee', 'leader': 'leader', 'manager': 'manager'}.get(role)

    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return users

    def write(self, vals):
        result = super().write(vals)
        if _WATCHED_FIELDS & set(vals):
            self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result


class ResGroups(models.Model):
    _inherit = 'res.groups'

    def write(self, vals):
        result = super().write(vals)
        if {'user_ids', 'implied_ids'} & set(vals):
            self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result
