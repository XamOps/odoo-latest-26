# -*- coding: utf-8 -*-
import re

from odoo import api, models
from odoo.exceptions import ValidationError

PARAM_DEVELOPMENT_DATA = 'xammer_dashboard.development_data'
KPI_FORMATS = ('number', 'percent', 'text')
CHART_TYPES = ('line', 'bar')
COLUMN_TYPES = ('text', 'number')
ICON_RE = re.compile(r'^fa-[a-z0-9-]{1,40}$')
MAX_POINTS = 60
MAX_SERIES = 8
MAX_COLUMNS = 12
MAX_ROWS = 200
MAX_TEXT = 200


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class XammerDashboardProviderSample(models.AbstractModel):
    """Static fixtures read from the widget configuration, for development and tests only.

    It touches no business model and is **off by default**: it is available only when the
    system parameter ``xammer_dashboard.development_data`` is ``True``. The optional addon
    ``xammer_dashboard_dev`` sets it. A production database never has it, so a widget bound to
    this provider shows a configuration message instead of figures.
    """
    _name = 'xammer.dashboard.provider.sample'
    _inherit = ['xammer.dashboard.provider']
    _description = 'Dashboard Static Fixtures Provider (development only)'

    _provider_key = 'sample'  # historical key, kept so existing development widgets keep working
    _provider_label = 'Static fixtures (development only)'

    @api.model
    def _is_available(self):
        return self.env['ir.config_parameter'].sudo().get_param(PARAM_DEVELOPMENT_DATA) == 'True'

    @api.model
    def _validate_config(self, widget_type, config):
        error = self.env._
        text_keys = {'kpi': ('prefix', 'suffix', 'hint', 'comparison')}.get(widget_type, ())
        for key in text_keys:
            if key in config and not (isinstance(config[key], str) and len(config[key]) <= MAX_TEXT):
                raise ValidationError(error("'%s' must be a short text.", key))
        if widget_type == 'kpi':
            if 'value' not in config or not (_is_number(config['value']) or isinstance(config['value'], str)):
                raise ValidationError(error("A KPI needs a 'value' (number or text)."))
            if config.get('format', 'number') not in KPI_FORMATS:
                raise ValidationError(error("KPI 'format' must be one of: %s.", ', '.join(KPI_FORMATS)))
            if 'trend' in config and not _is_number(config['trend']):
                raise ValidationError(error("KPI 'trend' must be a number (percent change)."))
            if 'icon' in config and not (isinstance(config['icon'], str) and ICON_RE.match(config['icon'])):
                raise ValidationError(error("KPI 'icon' must be a Font Awesome class such as 'fa-users'."))
        elif widget_type == 'chart':
            if config.get('chart_type', 'line') not in CHART_TYPES:
                raise ValidationError(error("Chart 'chart_type' must be one of: %s.", ', '.join(CHART_TYPES)))
            labels = config.get('labels')
            datasets = config.get('datasets')
            if not isinstance(labels, list) or not 0 < len(labels) <= MAX_POINTS:
                raise ValidationError(error("A chart needs 1 to %s 'labels'.", MAX_POINTS))
            if not isinstance(datasets, list) or not 0 < len(datasets) <= MAX_SERIES:
                raise ValidationError(error("A chart needs 1 to %s 'datasets'.", MAX_SERIES))
            for dataset in datasets:
                if not (isinstance(dataset, dict) and isinstance(dataset.get('label'), str)
                        and isinstance(dataset.get('data'), list)
                        and len(dataset['data']) == len(labels)
                        and all(_is_number(v) for v in dataset['data'])):
                    raise ValidationError(error(
                        "Each dataset needs a 'label' and numeric 'data' with one value per label."))
        elif widget_type == 'table':
            columns = config.get('columns')
            rows = config.get('rows')
            if not isinstance(columns, list) or not 0 < len(columns) <= MAX_COLUMNS:
                raise ValidationError(error("A table needs 1 to %s 'columns'.", MAX_COLUMNS))
            if not isinstance(rows, list) or len(rows) > MAX_ROWS:
                raise ValidationError(error("A table 'rows' list can hold up to %s rows.", MAX_ROWS))
            for column in columns:
                if not (isinstance(column, dict) and isinstance(column.get('key'), str)
                        and isinstance(column.get('label'), str)
                        and column.get('type', 'text') in COLUMN_TYPES):
                    raise ValidationError(error("Each column needs a 'key' and a 'label'."))
            if not all(isinstance(row, dict) for row in rows):
                raise ValidationError(error("Each table row must be an object."))

    @api.model
    def _get_data(self, widget_type, config, filters):
        self._validate_config(widget_type, config)
        if widget_type == 'kpi':
            data = {key: config[key] for key in ('value', 'prefix', 'suffix', 'trend', 'comparison', 'hint', 'icon')
                    if key in config}
            data['format'] = config.get('format', 'number')
        elif widget_type == 'chart':
            data = {
                'chart_type': config.get('chart_type', 'line'),
                'labels': config['labels'],
                'datasets': [{'label': d['label'], 'data': d['data']} for d in config['datasets']],
            }
        else:
            keys = [column['key'] for column in config['columns']]
            data = {
                'columns': [{'key': c['key'], 'label': c['label'], 'type': c.get('type', 'text')}
                            for c in config['columns']],
                'rows': [{key: row.get(key) for key in keys} for row in config['rows']],
            }
        return data
