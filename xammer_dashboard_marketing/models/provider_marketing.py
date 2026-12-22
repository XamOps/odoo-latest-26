# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.misc import format_date

# Widget type -> metrics this provider can serve. Each metric is implemented by a method
# named ``_<widget_type>_<metric>``. The configuration only selects from this whitelist.
METRICS = {
    'kpi': (
        'leads_total', 'leads_new', 'leads_qualified', 'leads_converted', 'conversion_rate',
        'website_visitors', 'website_page_views',
    ),
    'chart': ('leads_over_time', 'leads_by_source', 'lead_status', 'website_traffic'),
    'table': ('recent_leads',),
}
ALLOWED_KEYS = {'metric', 'limit'}
DEFAULT_LIMIT = 10
MAX_LIMIT = 50


class XammerDashboardProviderMarketing(models.AbstractModel):
    """Marketing figures from crm.lead, utm.medium, website.visitor and website.track.

    Every lead figure is limited to **Marketing leads**: leads whose UTM medium is flagged as a
    Marketing source (see ``marketing_scope.py``). Lost (archived) Marketing leads are included.

    * Total Marketing Leads: created up to the end of the selected period.
    * New Marketing Leads: created in the selected period.
    * Qualified: created in the period and moved past the first CRM pipeline stage (whether
      still open, won or lost). Converting a lead into an opportunity alone does not qualify it.
    * Converted: created in the period and marked won (``won_status = won``).
    * Conversion rate: converted / new, in percent.

    Business data is read with the calling user's rights: access rights and record rules apply.
    Only the list of Marketing mediums (configuration) is read with ``sudo()``.
    """
    _name = 'xammer.dashboard.provider.marketing'
    _inherit = ['xammer.dashboard.provider']
    _description = 'Dashboard Marketing Data Provider'

    _provider_key = 'marketing'
    _provider_label = 'Marketing (CRM and website)'

    # ------------------------------------------------------------------ contract
    @api.model
    def _metrics(self):
        """Widget type -> metric names. Extend in another file of this addon (or a later addon)
        by overriding this method and adding ``_<type>_<metric>`` methods."""
        return METRICS

    @api.model
    def _validate_config(self, widget_type, config):
        error = self.env._
        unknown = set(config) - ALLOWED_KEYS
        if unknown:
            raise ValidationError(error("Unknown configuration key(s): %s.", ', '.join(sorted(unknown))))
        metric = config.get('metric')
        available = self._metrics().get(widget_type, ())
        if metric not in available:
            raise ValidationError(error(
                "A %(type)s widget needs a 'metric' among: %(metrics)s.",
                type=widget_type, metrics=', '.join(available) or '-'))
        if 'limit' in config:
            limit = config['limit']
            if metric != 'recent_leads':
                raise ValidationError(error("'limit' only applies to the 'recent_leads' table."))
            if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
                raise ValidationError(error("'limit' must be a whole number between 1 and %s.", MAX_LIMIT))

    @api.model
    def _get_data(self, widget_type, config, filters):
        self._validate_config(widget_type, config)
        self._check_marketing_access()
        period = self._get_period(filters)
        method = getattr(self, '_%s_%s' % (widget_type, config['metric']))
        return method(period, config)

    @api.model
    def _check_marketing_access(self):
        """Marketing figures are for Marketing Dashboard users and Dashboard Administrators.

        This guards a marketing widget that was placed in a dashboard shared with other groups.
        """
        user = self.env.user
        if not (user.has_group('xammer_dashboard_marketing.group_marketing_dashboard')
                or user.has_group('xammer_dashboard.group_dashboard_admin')):
            raise AccessError(self.env._("Marketing data is restricted to the Marketing Dashboard group."))

    # ------------------------------------------------------------------ helpers
    @api.model
    def _leads(self):
        """crm.lead as the current user, lost (archived) leads included."""
        return self.env['crm.lead'].with_context(active_test=False)

    @api.model
    def _marketing_medium_ids(self):
        """Mediums flagged as Marketing sources. Configuration, read as superuser: the flag is
        only visible to Dashboard Administrators, yet it decides what everyone's figures count."""
        return self.env['utm.medium'].sudo().with_context(active_test=False).search(
            [('xammer_marketing', '=', True)]).ids

    @api.model
    def _marketing_domain(self):
        """The Marketing lead rule, as a domain. No flagged medium means no Marketing lead."""
        medium_ids = self._marketing_medium_ids()
        return [('medium_id', 'in', medium_ids)] if medium_ids else [('id', '=', 0)]

    @api.model
    def _marketing_leads(self, *domains):
        """Domain: Marketing leads, combined with the given domains."""
        result = list(self._marketing_domain())
        for domain in domains:
            result += list(domain or [])
        return result

    @api.model
    def _first_stage(self):
        return self.env['crm.stage'].search([], order='sequence, id', limit=1)

    @api.model
    def _qualified_domain(self):
        """Moved past the first pipeline stage (open, won or lost)."""
        first = self._first_stage()
        return [('stage_id', '!=', False)] + ([('stage_id', '!=', first.id)] if first else [])

    @api.model
    def _jsonable(self, domain):
        return [
            (term[0], term[1], fields.Datetime.to_string(term[2]) if hasattr(term[2], 'hour') else term[2])
            if isinstance(term, (list, tuple)) else term
            for term in domain
        ]

    @api.model
    def _records(self, name, domain):
        """Link to the leads a figure counts. Odoo opens it with the user's own rights."""
        return {'model': 'crm.lead', 'name': name, 'domain': self._jsonable(domain)}

    @api.model
    def _status_distribution(self, domain, name):
        """Leads per CRM stage, in pipeline order; lost leads are grouped under "Lost"."""
        groups = self._leads()._read_group(domain, ['won_status', 'stage_id'], ['__count'])
        lost = self.env._("Lost")
        counts, order, terms = {}, {}, {}
        for won_status, stage, count in groups:
            if won_status == 'lost':
                label, sequence, term = lost, float('inf'), [('won_status', '=', 'lost')]
            else:
                label = stage.display_name or self.env._("No stage")
                sequence = (stage.sequence, stage.id) if stage else (-1, 0)
                term = [('won_status', '!=', 'lost'), ('stage_id', '=', stage.id or False)]
            counts[label] = counts.get(label, 0) + count
            order[label] = sequence if label != lost else (float('inf'), 0)
            terms[label] = term
        labels = sorted(counts, key=lambda label: order[label])
        if not labels:
            return {'chart_type': 'bar', 'labels': [], 'datasets': []}
        return {
            'chart_type': 'bar',
            'labels': labels,
            'datasets': [{'label': self.env._("Leads"), 'data': [counts[label] for label in labels]}],
            'segments': [self._records('%s: %s' % (name, label), domain + terms[label]) for label in labels],
        }

    @api.model
    def _source_distribution(self, domain, name):
        """Marketing leads per Marketing source (UTM medium), largest first."""
        groups = self._leads()._read_group(domain, ['medium_id'], ['__count'], order='__count desc')
        groups = [(medium, count) for medium, count in groups if medium]
        if not groups:
            return {'chart_type': 'bar', 'labels': [], 'datasets': []}
        return {
            'chart_type': 'bar',
            'labels': [medium.display_name for medium, _count in groups],
            'datasets': [{'label': self.env._("Leads"), 'data': [count for _medium, count in groups]}],
            'segments': [self._records('%s: %s' % (name, medium.display_name), domain + [('medium_id', '=', medium.id)])
                         for medium, _count in groups],
        }

    @api.model
    def _in_period(self, field, start, end):
        return [(field, '>=', start), (field, '<', end)]

    @api.model
    def _trend(self, current, previous):
        """Percent change against the previous period, or None when there is no baseline."""
        if not previous:
            return None
        return round((current - previous) / previous * 100, 1)

    @api.model
    def _kpi(self, value, hint, icon, trend=None, fmt='number', period=None):
        data = {'value': value, 'format': fmt, 'hint': hint, 'icon': icon}
        if trend is not None:
            data['trend'] = trend
            if period:
                data['comparison'] = self._comparison_label(period)
        return data

    @api.model
    def _comparison_label(self, period):
        days = period['days']
        if days == 1:
            return self.env._("vs previous day")
        return self.env._("vs previous %s days", days)

    @api.model
    def _bucket_date(self, value, granularity):
        value = value.date() if hasattr(value, 'date') else value
        return value.replace(day=1) if granularity == 'month' else value

    @api.model
    def _series(self, model, date_field, domain, period):
        """Counts per bucket of the period, zero-filled."""
        granularity = period['granularity']
        groups = model._read_group(
            domain + self._in_period(date_field, period['start'], period['end']),
            ['%s:%s' % (date_field, granularity)], ['__count'])
        counts = {}
        for key, count in groups:
            bucket = self._bucket_date(key, granularity)
            counts[bucket] = counts.get(bucket, 0) + count
        return [counts.get(bucket, 0) for bucket in period['buckets']]

    @api.model
    def _bucket_labels(self, period):
        pattern = 'd MMM' if period['granularity'] == 'day' else 'MMM yyyy'
        return [format_date(self.env, bucket, date_format=pattern) for bucket in period['buckets']]

    @api.model
    def _time_chart(self, period, datasets):
        """Line chart payload; empty (so the UI shows its empty state) when every value is zero."""
        if not any(any(dataset['data']) for dataset in datasets):
            return {'chart_type': 'line', 'labels': [], 'datasets': []}
        return {'chart_type': 'line', 'labels': self._bucket_labels(period), 'datasets': datasets}

    # ------------------------------------------------------------------ KPI cards
    @api.model
    def _period_domain(self, period, previous=False):
        start, end = (period['prev_start'], period['prev_end']) if previous else (period['start'], period['end'])
        return self._in_period('create_date', start, end)

    @api.model
    def _count_new(self, period, extra=None, previous=False):
        return self._leads().search_count(self._marketing_leads(self._period_domain(period, previous), extra))

    @api.model
    def _new_kpi(self, period, name, hint, icon, extra=None):
        current = self._count_new(period, extra)
        previous = self._count_new(period, extra, previous=True)
        data = self._kpi(current, hint, icon, self._trend(current, previous), period=period)
        data['records'] = self._records(name, self._marketing_leads(self._period_domain(period), extra))
        return data

    @api.model
    def _kpi_leads_total(self, period, config):
        domain = self._marketing_leads([('create_date', '<', period['end'])])
        data = self._kpi(self._leads().search_count(domain),
                         self.env._("All Marketing leads up to the end of the period"), 'fa-database')
        data['records'] = self._records(self.env._("Total Marketing Leads"), domain)
        return data

    @api.model
    def _kpi_leads_new(self, period, config):
        return self._new_kpi(period, self.env._("New Marketing Leads"),
                             self.env._("Created in the period"), 'fa-user-plus')

    @api.model
    def _kpi_leads_qualified(self, period, config):
        return self._new_kpi(period, self.env._("Qualified Leads"),
                             self.env._("New, moved past the first pipeline stage"), 'fa-check-circle',
                             self._qualified_domain())

    @api.model
    def _kpi_leads_converted(self, period, config):
        return self._new_kpi(period, self.env._("Converted Leads"),
                             self.env._("New, marked won"), 'fa-trophy', [('won_status', '=', 'won')])

    @api.model
    def _kpi_conversion_rate(self, period, config):
        new = self._count_new(period)
        hint = self.env._("Won / new Marketing leads in the period")
        if not new:
            return {'value': None, 'format': 'percent', 'hint': hint, 'icon': 'fa-percent'}
        won = self._count_new(period, [('won_status', '=', 'won')])
        data = self._kpi(round(won / new * 100, 1), hint, 'fa-percent', fmt='percent')
        data['records'] = self._records(self.env._("Converted Leads"), self._marketing_leads(
            self._period_domain(period), [('won_status', '=', 'won')]))
        return data

    @api.model
    def _kpi_website_visitors(self, period, config):
        Visitor = self.env['website.visitor']
        current = Visitor.search_count(self._in_period('create_date', period['start'], period['end']))
        previous = Visitor.search_count(self._in_period('create_date', period['prev_start'], period['prev_end']))
        return self._kpi(current, self.env._("New visitors tracked by Odoo Website"), 'fa-globe',
                         self._trend(current, previous), period=period)

    @api.model
    def _kpi_website_page_views(self, period, config):
        Track = self.env['website.track']
        current = Track.search_count(self._in_period('visit_datetime', period['start'], period['end']))
        previous = Track.search_count(self._in_period('visit_datetime', period['prev_start'], period['prev_end']))
        return self._kpi(current, self.env._("Tracked pages only"), 'fa-eye',
                         self._trend(current, previous), period=period)

    # ------------------------------------------------------------------ charts
    @api.model
    def _chart_leads_over_time(self, period, config):
        Lead = self._leads()
        marketing = self._marketing_domain()
        return self._time_chart(period, [
            {'label': self.env._("New Marketing leads"), 'data': self._series(Lead, 'create_date', marketing, period)},
            {'label': self.env._("Converted"),
             'data': self._series(Lead, 'create_date', marketing + [('won_status', '=', 'won')], period)},
        ])

    @api.model
    def _chart_website_traffic(self, period, config):
        return self._time_chart(period, [
            {'label': self.env._("New visitors"),
             'data': self._series(self.env['website.visitor'], 'create_date', [], period)},
            {'label': self.env._("Page views"),
             'data': self._series(self.env['website.track'], 'visit_datetime', [], period)},
        ])

    @api.model
    def _chart_leads_by_source(self, period, config):
        return self._source_distribution(self._marketing_leads(self._period_domain(period)),
                                         self.env._("Marketing leads"))

    @api.model
    def _chart_lead_status(self, period, config):
        return self._status_distribution(self._marketing_leads(self._period_domain(period)),
                                         self.env._("Marketing leads"))

    # ------------------------------------------------------------------ table
    @api.model
    def _table_recent_leads(self, period, config):
        leads = self._leads().search(
            self._marketing_leads(self._period_domain(period)),
            order='create_date desc, id desc', limit=config.get('limit', DEFAULT_LIMIT))
        lost = self.env._("Lost")
        rows = []
        for lead in leads:
            created = fields.Datetime.context_timestamp(lead, lead.create_date).date()
            rows.append({
                'lead': lead.name,
                'medium': lead.medium_id.display_name,
                'source': lead.source_id.display_name or '-',
                'stage': lost if lead.won_status == 'lost' else (lead.stage_id.display_name or ''),
                'created': format_date(self.env, created),
            })
        return {
            'columns': [
                {'key': 'lead', 'label': self.env._("Lead"), 'type': 'text'},
                {'key': 'medium', 'label': self.env._("Marketing Source"), 'type': 'text'},
                {'key': 'source', 'label': self.env._("UTM Source"), 'type': 'text'},
                {'key': 'stage', 'label': self.env._("CRM Status"), 'type': 'text'},
                {'key': 'created', 'label': self.env._("Created"), 'type': 'text'},
            ],
            'rows': rows,
        }
