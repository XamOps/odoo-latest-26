# -*- coding: utf-8 -*-
from odoo import api, fields, models


class XammerDashboard(models.Model):
    _name = 'xammer.dashboard'
    _description = 'Xammer Dashboard'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    description = fields.Text(translate=True)
    category = fields.Char(
        translate=True,
        help="Groups dashboards in the sidebar, for example a department name. "
             "Dashboards without a category appear under 'Dashboards'.")
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    section_ids = fields.One2many('xammer.dashboard.section', 'dashboard_id', string='Sections')
    group_ids = fields.Many2many(
        'res.groups', 'xammer_dashboard_res_groups_rel', 'dashboard_id', 'group_id',
        string='Authorized Groups',
        help="Users in at least one of these groups (directly or through an implied group) can open "
             "this dashboard. With no group, only Dashboard Administrators can see it.")
    section_count = fields.Integer(compute='_compute_section_count')

    @api.depends('section_ids')
    def _compute_section_count(self):
        data = self.env['xammer.dashboard.section'].with_context(active_test=False)._read_group(
            [('dashboard_id', 'in', self.ids)], ['dashboard_id'], ['__count'])
        counts = {dashboard.id: count for dashboard, count in data}
        for record in self:
            record.section_count = counts.get(record.id, 0)

    @api.model
    def get_navigation(self):
        """Dashboards and sections the current user may open (RPC entry point).

        Visibility comes from access rights and record rules applied to the calling user;
        nothing is computed with elevated rights.
        """
        dashboards = self.search([])
        sections = self.env['xammer.dashboard.section'].search([('dashboard_id', 'in', dashboards.ids)])
        by_dashboard = {}
        for section in sections:
            by_dashboard.setdefault(section.dashboard_id.id, []).append({
                'id': section.id,
                'name': section.name,
                'description': section.description or '',
                'coming_soon': section.coming_soon,
            })
        return [{
            'id': dashboard.id,
            'name': dashboard.name,
            'description': dashboard.description or '',
            'category': dashboard.category or '',
            'sections': by_dashboard.get(dashboard.id, []),
        } for dashboard in dashboards]
