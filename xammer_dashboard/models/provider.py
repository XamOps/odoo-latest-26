# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError

MAX_PERIOD_DAYS = 3660
DAILY_BUCKETS_MAX_DAYS = 92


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
    * ``filters`` is ``{'date_from': date|None, 'date_to': date|None, 'params': {...}}``. Dates are
      validated; ``params`` only has a checked shape, so validate the keys you read.

    Payloads (``widget_type`` -> dict)::

        kpi:   {'value': 12, 'format': 'number|percent|text', 'prefix': '', 'suffix': '',
                'trend': 4.2, 'comparison': '', 'hint': '', 'icon': 'fa-users'}
        chart: {'chart_type': 'line|bar', 'labels': [...],
                'datasets': [{'label': '', 'data': [...]}]}
        table: {'columns': [{'key': '', 'label': '', 'type': 'text|number'}],
                'rows': [{'<key>': value}]}

    A KPI may add ``'comparison': 'vs previous 30 days'``, shown next to ``trend``. Provide a
    ``trend`` only when a real comparison period exists.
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
            if model._provider_key and model._is_available():
                providers[model._provider_key] = model
        return providers

    @api.model
    def _is_available(self):
        """Whether this provider may be used on this database. Unavailable providers are not
        offered in the widget form and their widgets show a configuration message."""
        return True

    @api.model
    def _validate_config(self, widget_type, config):
        """Raise ValidationError when ``config`` does not suit ``widget_type``."""
        return None

    @api.model
    def _get_filter_definitions(self, widget_type, config, filters):
        """Extra filter controls this widget understands, shown above the section.

        Each definition is a dict, merged by ``name`` across the widgets of a section:

        * ``{'name', 'type': 'select', 'label', 'all_label', 'options': [{'value', 'label'}]}``
        * ``{'name', 'type': 'toggle', 'label'}``
        * ``{'name', 'type': 'search', 'label', 'placeholder'}``

        The client sends the chosen values back in ``filters['params']``; the provider must
        validate them, like any client input.
        """
        return []

    @api.model
    def _get_data(self, widget_type, config, filters):
        raise NotImplementedError()

    @api.model
    def _get_period(self, filters):
        """Resolve validated ``filters`` to a period usable by any provider.

        Missing dates default to the 30 days ending today. Day boundaries follow the user's
        timezone and are returned as naive UTC datetimes, ready for ORM domains.

        Returns a dict with:

        * ``date_from``, ``date_to``: inclusive local dates;
        * ``start``, ``end``: UTC datetimes, ``end`` exclusive;
        * ``prev_start``, ``prev_end``: the preceding period of the same length;
        * ``days``: length of the period in days;
        * ``granularity``: ``'day'`` (up to 92 days) or ``'month'``;
        * ``buckets``: first date of every day or month bucket covering the period.
        """
        filters = filters or {}
        date_to = filters.get('date_to') or fields.Date.context_today(self)
        date_from = filters.get('date_from') or date_to - timedelta(days=29)
        days = (date_to - date_from).days + 1
        if days < 1 or days > MAX_PERIOD_DAYS:
            raise UserError(self.env._("The period must be between 1 day and 10 years."))
        tz = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')

        def to_utc(day):
            return tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

        prev_to = date_from - timedelta(days=1)
        prev_from = prev_to - timedelta(days=days - 1)
        granularity = 'day' if days <= DAILY_BUCKETS_MAX_DAYS else 'month'
        if granularity == 'day':
            buckets = [date_from + timedelta(days=i) for i in range(days)]
        else:
            buckets, current = [], date_from.replace(day=1)
            while current <= date_to:
                buckets.append(current)
                current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
        return {
            'date_from': date_from,
            'date_to': date_to,
            'start': to_utc(date_from),
            'end': to_utc(date_to + timedelta(days=1)),
            'prev_start': to_utc(prev_from),
            'prev_end': to_utc(date_from),
            'days': days,
            'granularity': granularity,
            'buckets': buckets,
        }
