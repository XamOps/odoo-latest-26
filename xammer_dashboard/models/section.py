# -*- coding: utf-8 -*-
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

MAX_PARAMS = 20
MAX_PARAM_TEXT = 200

class XammerDashboardSection(models.Model):
    _name = 'xammer.dashboard.section'
    _description = 'Xammer Dashboard Section'
    _order = 'dashboard_id, sequence, id'

    name = fields.Char(required=True, translate=True)
    dashboard_id = fields.Many2one('xammer.dashboard', string='Dashboard', required=True,
                                   ondelete='cascade', index=True)
    description = fields.Text(translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    coming_soon = fields.Boolean(
        string='Coming Soon',
        help="The section stays in the navigation with a 'Coming soon' badge, but its figures are not "
             "presented as ready: users see a notice instead of the widgets. Dashboard Administrators "
             "still see the widgets, as a preview, to finish and verify them.")
    widget_ids = fields.One2many('xammer.dashboard.widget', 'section_id', string='Widgets')

    @api.model
    def _sanitize_filters(self, filters):
        """Validate client filters; return {'date_from': date|None, 'date_to': date|None}."""
        filters = filters or {}
        if not isinstance(filters, dict):
            raise UserError(self.env._("Invalid filters."))
        result = {}
        for key in ('date_from', 'date_to'):
            value = filters.get(key) or None
            if value is not None:
                try:
                    value = date.fromisoformat(value)
                except (TypeError, ValueError):
                    raise UserError(self.env._("Invalid date filter."))
            result[key] = value
        if result['date_from'] and result['date_to'] and result['date_from'] > result['date_to']:
            raise UserError(self.env._("The start date must not be after the end date."))
        result['params'] = self._sanitize_params(filters.get('params'))
        return result

    @api.model
    def _sanitize_params(self, params):
        """Provider-specific filter values (search text, selections, page). Only the shape is
        checked here: scalars and short lists of integers. Each provider validates its own keys."""
        if not params:
            return {}
        if not isinstance(params, dict) or len(params) > MAX_PARAMS:
            raise UserError(self.env._("Invalid filters."))
        clean = {}
        for key, value in params.items():
            if not (isinstance(key, str) and 0 < len(key) <= 40):
                raise UserError(self.env._("Invalid filters."))
            if isinstance(value, list):
                if len(value) > 50 or not all(isinstance(v, int) and not isinstance(v, bool) for v in value):
                    raise UserError(self.env._("Invalid filters."))
            elif isinstance(value, str):
                if len(value) > MAX_PARAM_TEXT:
                    raise UserError(self.env._("Invalid filters."))
            elif not (value is None or isinstance(value, (bool, int, float))):
                raise UserError(self.env._("Invalid filters."))
            clean[key] = value
        return clean

    @api.model
    def get_section_data(self, section_id, filters=None):
        """Widgets of a section with their data (RPC entry point).

        The section is looked up with a search, so access rights and record rules of the
        calling user decide whether it exists for them. A failing widget reports its own
        error and does not break the others.
        """
        if not isinstance(section_id, int) or isinstance(section_id, bool):
            raise UserError(self.env._("Invalid section."))
        filters = self._sanitize_filters(filters)
        section = self.search([('id', '=', section_id)])
        if not section or not section.dashboard_id.filtered('active'):
            raise AccessError(self.env._("You are not allowed to access this dashboard section."))
        widgets = self.env['xammer.dashboard.widget'].search([('section_id', '=', section.id)])
        if section.coming_soon and not self.env.user.has_group('xammer_dashboard.group_dashboard_admin'):
            # Not computed at all for regular users: unfinished figures never leave the server.
            widgets = widgets.browse()
        definitions = {}
        for widget in widgets:
            for definition in widget._get_filter_definitions(filters):
                definitions.setdefault(definition['name'], definition)
        return {
            'id': section.id,
            'name': section.name,
            'description': section.description or '',
            'coming_soon': section.coming_soon,
            'generated_at': fields.Datetime.to_string(fields.Datetime.now()),
            'filters': list(definitions.values()),
            'widgets': [widget._get_payload(filters) for widget in widgets],
        }
