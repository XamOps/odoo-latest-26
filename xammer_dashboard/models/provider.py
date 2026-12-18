# -*- coding: utf-8 -*-
from odoo import api, models


class XammerDashboardProvider(models.AbstractModel):
    """Extension point for dashboard data.

    A module adds a provider without touching this addon::

        class MyProvider(models.AbstractModel):
            _name = 'my.dashboard.provider'
            _inherit = ['xammer.dashboard.provider']
            _description = 'My dashboard provider'

            _provider_key = 'my_key'
            _provider_label = 'My data'

            @api.model
            def _validate_config(self, widget_type, config):
                ...  # raise ValidationError for unsupported configuration

            @api.model
            def _get_data(self, widget_type, config, filters):
                ...  # return the payload documented below

    Rules for providers:

    * Run with ``self.env`` as is, which is the calling user's environment. Do not use
      ``sudo()``, so the user's access rights and record rules apply to the business data.
    * Read data with the ORM (``search``, ``_read_group``). Never build SQL from the widget
      configuration and never evaluate it as code.
    * ``filters`` is ``{'date_from': date|None, 'date_to': date|None}``, already validated.

    Payloads (``widget_type`` -> dict)::

        kpi:   {'value': 12, 'format': 'number|percent|text', 'prefix': '', 'suffix': '',
                'trend': 4.2, 'hint': '', 'icon': 'fa-users'}
        chart: {'chart_type': 'line|bar', 'labels': [...],
                'datasets': [{'label': '', 'data': [...]}]}
        table: {'columns': [{'key': '', 'label': '', 'type': 'text|number'}],
                'rows': [{'<key>': value}]}

    Any payload may carry ``'is_sample': True`` to show the "Sample data" badge.
    """
    _name = 'xammer.dashboard.provider'
    _description = 'Dashboard Data Provider'

    _provider_key = None
    _provider_label = None

    @api.model
    def _get_providers(self):
        """Registered providers: {key: model}. Providers inherit this model directly."""
        registry = self.env.registry
        providers = {}
        for name in registry['xammer.dashboard.provider']._inherit_children:
            model = self.env[name]
            if model._provider_key:
                providers[model._provider_key] = model
        return providers

    @api.model
    def _validate_config(self, widget_type, config):
        """Raise ValidationError when ``config`` does not suit ``widget_type``."""
        return None

    @api.model
    def _get_data(self, widget_type, config, filters):
        raise NotImplementedError()
