# -*- coding: utf-8 -*-
import json
import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

MAX_CONFIG_SIZE = 64 * 1024


class XammerDashboardWidget(models.Model):
    _name = 'xammer.dashboard.widget'
    _description = 'Xammer Dashboard Widget'
    _order = 'section_id, sequence, id'

    name = fields.Char(required=True, translate=True)
    section_id = fields.Many2one('xammer.dashboard.section', string='Section', required=True,
                                 ondelete='cascade', index=True)
    dashboard_id = fields.Many2one(related='section_id.dashboard_id', store=True, index=True)
    widget_type = fields.Selection([
        ('kpi', 'KPI Card'),
        ('chart', 'Chart'),
        ('table', 'Data Table'),
    ], string='Widget Type', required=True, default='kpi')
    provider = fields.Selection(
        selection='_selection_provider', string='Data Provider', required=True, default='sample',
        help="Source of the widget data. Other modules register their own providers.")
    config = fields.Text(
        string='Configuration', default='{}',
        help="JSON object read by the data provider. It is data only: it is never executed "
             "as code or SQL.")
    width = fields.Selection([
        ('auto', 'Automatic'),
        ('sixth', 'One sixth'),
        ('quarter', 'One quarter'),
        ('third', 'One third'),
        ('half', 'Half'),
        ('full', 'Full width'),
    ], default='auto', required=True,
        help="Space the widget takes on a wide screen. Automatic: a quarter for KPI cards, half "
             "for charts, full width for tables. Narrower screens reflow it.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    @api.model
    def _selection_provider(self):
        providers = self.env['xammer.dashboard.provider']._get_providers()
        return [(key, model._provider_label or key) for key, model in providers.items()]

    # ------------------------------------------------------------------ validation
    def _parse_config(self):
        """Return the configuration as a dict, or raise ValidationError."""
        self.ensure_one()
        raw = (self.config or '').strip() or '{}'
        if len(raw) > MAX_CONFIG_SIZE:
            raise ValidationError(self.env._("The configuration of '%s' is too large.", self.name))
        try:
            config = json.loads(raw)
        except ValueError:
            raise ValidationError(self.env._("The configuration of '%s' is not valid JSON.", self.name))
        if not isinstance(config, dict):
            raise ValidationError(self.env._("The configuration of '%s' must be a JSON object.", self.name))
        return config

    @api.constrains('config', 'provider', 'widget_type')
    def _check_config(self):
        providers = self.env['xammer.dashboard.provider']._get_providers()
        for widget in self:
            config = widget._parse_config()
            provider = providers.get(widget.provider)
            if provider is None:
                raise ValidationError(self.env._(
                    "The data provider '%s' is not available on this server.", widget.provider))
            provider._validate_config(widget.widget_type, config)

    # ------------------------------------------------------------------ data
    def _get_filter_definitions(self, filters):
        """Filter controls declared by this widget's provider. Never raises."""
        self.ensure_one()
        provider = self.env['xammer.dashboard.provider']._get_providers().get(self.provider)
        if provider is None:
            return []
        try:
            return provider._get_filter_definitions(self.widget_type, self._parse_config(), filters) or []
        except (AccessError, UserError, ValidationError):
            return []

    def _get_payload(self, filters):
        """Widget description with its data, or its error (never raises)."""
        self.ensure_one()
        payload = {
            'id': self.id,
            'name': self.name,
            'widget_type': self.widget_type,
            'width': self.width,
            'data': None,
            'error': None,
            'error_code': None,  # access | config | error
        }
        try:
            # The savepoint keeps a failing provider from poisoning the transaction.
            with self.env.cr.savepoint():
                provider = self.env['xammer.dashboard.provider']._get_providers().get(self.provider)
                if provider is None:
                    payload['error_code'] = 'config'
                    raise UserError(self.env._(
                        "This widget is not configured: its data provider is not available on this "
                        "server. Please contact your administrator."))
                payload['data'] = provider._get_data(self.widget_type, self._parse_config(), filters)
        except AccessError:
            payload['error'] = self.env._("You are not allowed to see this data.")
            payload['error_code'] = 'access'
        except (UserError, ValidationError) as exc:
            payload['error'] = str(exc)
            payload['error_code'] = payload['error_code'] or 'error'
        except Exception:  # noqa: BLE001 - one broken widget must not break the dashboard
            _logger.exception("Dashboard widget %s failed", self.id)
            payload['error'] = self.env._("This widget could not be loaded.")
            payload['error_code'] = 'error'
        return payload
