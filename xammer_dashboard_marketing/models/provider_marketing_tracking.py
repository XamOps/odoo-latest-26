# -*- coding: utf-8 -*-
"""Lead tracking metrics of the Marketing provider: where leads come from, their CRM stage,
their owner and their next follow-up.

Source tracking uses the UTM *medium* of the lead, which the lead creation workflows set:

* ``utm.utm_medium_website``: set by ``website_crm`` on every lead created by a website form.
* ``xammer_livechat_ai.utm_medium_website_chatbot``: set by the Xammer chatbot on its leads.
* Anything else is "Other". Nothing is deduced from names, descriptions or text.

Every metric below applies the same filters (period, source, stage, assignee, unassigned, search),
so the cards, charts and table always describe the same selection of leads.
"""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import format_date

TRACKING_METRICS = {
    'kpi': (
        'tracking_total', 'tracking_website', 'tracking_chatbot',
        'tracking_unassigned', 'tracking_in_progress', 'tracking_converted',
    ),
    'chart': ('tracking_by_source', 'tracking_by_stage', 'tracking_by_assignee', 'tracking_over_time'),
    'table': ('tracking_leads',),
}
TRACKING_FILTERS = ('source', 'stage_id', 'user_id', 'unassigned', 'q', 'page')
SOURCES = ('website', 'chatbot', 'other')
MEDIUM_XMLIDS = {
    'website': 'utm.utm_medium_website',
    'chatbot': 'xammer_livechat_ai.utm_medium_website_chatbot',
}
PAGE_SIZE = 20
MAX_PAGE = 100000
MAX_SEARCH = 100
ASSIGNEE_LIMIT = 10
ASSIGNEE_OPTIONS = 100
ACTIVITY_TONES = {'overdue': 'danger', 'today': 'warning', 'planned': 'success'}


class XammerDashboardProviderMarketingTracking(models.AbstractModel):
    _inherit = 'xammer.dashboard.provider.marketing'

    # ------------------------------------------------------------------ registry and filters
    @api.model
    def _metrics(self):
        metrics = dict(super()._metrics())
        for widget_type, names in TRACKING_METRICS.items():
            metrics[widget_type] = tuple(metrics.get(widget_type, ())) + names
        return metrics

    @api.model
    def _is_tracking(self, widget_type, config):
        return config.get('metric') in TRACKING_METRICS.get(widget_type, ())

    @api.model
    def _tracking_params(self, filters):
        """Validated tracking filters from ``filters['params']``."""
        raw = (filters or {}).get('params') or {}
        error = self.env._("Invalid filters.")
        if set(raw) - set(TRACKING_FILTERS):
            raise UserError(error)

        def whole(value, maximum=None):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1 or (maximum and value > maximum):
                raise UserError(error)
            return value

        params = {}
        if raw.get('source') is not None:
            if raw['source'] not in SOURCES:
                raise UserError(error)
            params['source'] = raw['source']
        if raw.get('stage_id') is not None:
            params['stage_id'] = whole(raw['stage_id'])
        if raw.get('user_id') is not None:
            params['user_id'] = whole(raw['user_id'])
        if raw.get('unassigned') is not None:
            if raw['unassigned'] is not True:
                raise UserError(error)
            params['unassigned'] = True
        if raw.get('q') is not None:
            if not isinstance(raw['q'], str) or len(raw['q']) > MAX_SEARCH:
                raise UserError(error)
            if raw['q'].strip():
                params['q'] = raw['q'].strip()
        params['page'] = whole(raw['page'], MAX_PAGE) if raw.get('page') is not None else 1
        return params

    @api.model
    def _get_filter_definitions(self, widget_type, config, filters):
        if not self._is_tracking(widget_type, config):
            return super()._get_filter_definitions(widget_type, config, filters)
        try:
            self._check_marketing_access()
        except AccessError:
            return []
        mediums = self._source_mediums()
        sources = [{'value': 'website', 'label': self.env._("Website")}]
        if mediums['chatbot']:
            sources.append({'value': 'chatbot', 'label': self.env._("Website Chatbot")})
        sources.append({'value': 'other', 'label': self.env._("Other")})
        stages = self.env['crm.stage'].search([], order='sequence, id')
        owners = self._leads()._read_group([('user_id', '!=', False)], ['user_id'], ['__count'],
                                           order='user_id', limit=ASSIGNEE_OPTIONS)
        return [
            {'name': 'q', 'type': 'search', 'label': self.env._("Search"),
             'placeholder': self.env._("Search name, email or phone")},
            {'name': 'source', 'type': 'select', 'label': self.env._("Source"),
             'all_label': self.env._("All sources"), 'options': sources},
            {'name': 'stage_id', 'type': 'select', 'label': self.env._("Status"),
             'all_label': self.env._("All statuses"),
             'options': [{'value': stage.id, 'label': stage.name} for stage in stages]},
            {'name': 'user_id', 'type': 'select', 'label': self.env._("Assigned to"),
             'all_label': self.env._("All assignees"),
             'options': [{'value': user.id, 'label': user.name} for user, _count in owners]},
            {'name': 'unassigned', 'type': 'toggle', 'label': self.env._("Unassigned only")},
        ]

    # ------------------------------------------------------------------ domains
    @api.model
    def _source_mediums(self):
        """{'website': id|False, 'chatbot': id|False}, resolved without reading any record."""
        data = self.env['ir.model.data']
        return {key: data._xmlid_to_res_id(xmlid, raise_if_not_found=False) or False
                for key, xmlid in MEDIUM_XMLIDS.items()}

    @api.model
    def _source_domain(self, source):
        mediums = self._source_mediums()
        if source in ('website', 'chatbot'):
            return [('medium_id', '=', mediums[source])] if mediums[source] else [('id', '=', 0)]
        known = [medium for medium in mediums.values() if medium]
        return ['|', ('medium_id', '=', False), ('medium_id', 'not in', known)] if known else []

    @api.model
    def _tracking_base(self, params, source=None):
        """Domain of every filter except the period. ``source`` adds a fixed source on top."""
        domain = []
        if params.get('source'):
            domain += self._source_domain(params['source'])
        if source:
            domain += self._source_domain(source)
        if params.get('stage_id'):
            domain.append(('stage_id', '=', params['stage_id']))
        if params.get('unassigned'):
            domain.append(('user_id', '=', False))
        elif params.get('user_id'):
            domain.append(('user_id', '=', params['user_id']))
        if params.get('q'):
            domain += ['|', '|', ('name', 'ilike', params['q']),
                       ('email_from', 'ilike', params['q']), ('phone', 'ilike', params['q'])]
        return domain

    @api.model
    def _tracking_domain(self, period, params, source=None, extra=None, previous=False):
        start, end = (period['prev_start'], period['prev_end']) if previous else (period['start'], period['end'])
        return self._in_period('create_date', start, end) + self._tracking_base(params, source) + (extra or [])

    @api.model
    def _first_stage(self):
        return self.env['crm.stage'].search([], order='sequence, id', limit=1)

    # ------------------------------------------------------------------ dispatch
    @api.model
    def _get_data(self, widget_type, config, filters):
        if not self._is_tracking(widget_type, config):
            return super()._get_data(widget_type, config, filters)
        self._validate_config(widget_type, config)
        self._check_marketing_access()
        period = self._get_period(filters)
        params = self._tracking_params(filters)
        return getattr(self, '_%s_%s' % (widget_type, config['metric']))(period, params)

    # ------------------------------------------------------------------ KPI cards
    @api.model
    def _tracking_count_kpi(self, period, params, hint, icon, source=None, extra=None, trend=True):
        Lead = self._leads()
        current = Lead.search_count(self._tracking_domain(period, params, source, extra))
        change = None
        if trend:
            previous = Lead.search_count(self._tracking_domain(period, params, source, extra, previous=True))
            change = self._trend(current, previous)
        return self._kpi(current, hint, icon, change, period=period)

    @api.model
    def _kpi_tracking_total(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Created in the period"), 'fa-bullseye')

    @api.model
    def _kpi_tracking_website(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("From website forms"), 'fa-globe',
                                        source='website')

    @api.model
    def _kpi_tracking_chatbot(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("From the website chatbot"), 'fa-comments',
                                        source='chatbot')

    @api.model
    def _kpi_tracking_unassigned(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("No salesperson yet"), 'fa-user-times',
                                        extra=[('user_id', '=', False)], trend=False)

    @api.model
    def _kpi_tracking_in_progress(self, period, params):
        first = self._first_stage()
        extra = [('won_status', '=', 'pending')] + ([('stage_id', '!=', first.id)] if first else [])
        return self._tracking_count_kpi(period, params, self.env._("Open, past the first stage"),
                                        'fa-hourglass-half', extra=extra, trend=False)

    @api.model
    def _kpi_tracking_converted(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Marked won"), 'fa-trophy',
                                        extra=[('won_status', '=', 'won')])

    # ------------------------------------------------------------------ charts
    @api.model
    def _bar_chart(self, labels, counts, label):
        if not any(counts):
            return {'chart_type': 'bar', 'labels': [], 'datasets': []}
        return {'chart_type': 'bar', 'labels': labels, 'datasets': [{'label': label, 'data': counts}]}

    @api.model
    def _chart_tracking_by_source(self, period, params):
        Lead = self._leads()
        names = {'website': self.env._("Website"), 'chatbot': self.env._("Website Chatbot"),
                 'other': self.env._("Other")}
        counts = [Lead.search_count(self._tracking_domain(period, params, source=key)) for key in SOURCES]
        return self._bar_chart([names[key] for key in SOURCES], counts, self.env._("Leads"))

    @api.model
    def _chart_tracking_by_stage(self, period, params):
        groups = self._leads()._read_group(
            self._tracking_domain(period, params), ['stage_id'], ['__count'])
        groups = sorted(groups, key=lambda group: (group[0].sequence if group[0] else -1, group[0].id))
        labels = [stage.display_name or self.env._("No stage") for stage, _count in groups]
        return self._bar_chart(labels, [count for _stage, count in groups], self.env._("Leads"))

    @api.model
    def _chart_tracking_by_assignee(self, period, params):
        groups = self._leads()._read_group(
            self._tracking_domain(period, params), ['user_id'], ['__count'],
            order='__count desc', limit=ASSIGNEE_LIMIT)
        labels = [user.display_name or self.env._("Unassigned") for user, _count in groups]
        return self._bar_chart(labels, [count for _user, count in groups], self.env._("Leads"))

    @api.model
    def _chart_tracking_over_time(self, period, params):
        Lead = self._leads()
        names = {'website': self.env._("Website"), 'chatbot': self.env._("Website Chatbot"),
                 'other': self.env._("Other")}
        datasets = [{'label': names[key],
                     'data': self._series(Lead, 'create_date', self._tracking_base(params, key), period)}
                    for key in SOURCES]
        return self._time_chart(period, datasets)

    # ------------------------------------------------------------------ table
    @api.model
    def _lead_source(self, lead, mediums):
        """(label, sub label) of a lead's source, from its UTM medium only."""
        if mediums['website'] and lead.medium_id.id == mediums['website']:
            return self.env._("Website"), ''
        if mediums['chatbot'] and lead.medium_id.id == mediums['chatbot']:
            return self.env._("Website Chatbot"), ''
        return self.env._("Other"), lead.medium_id.display_name or lead.source_id.display_name or ''

    @api.model
    def _lead_status(self, lead, first_stage):
        stage = lead.stage_id.display_name or self.env._("No stage")
        if lead.won_status == 'lost':
            return {'text': stage, 'tone': 'danger', 'sub': self.env._("Lost")}
        if lead.won_status == 'won' or lead.stage_id.is_won:
            return {'text': stage, 'tone': 'success'}
        if first_stage and lead.stage_id == first_stage:
            return {'text': stage, 'tone': 'info'}
        return {'text': stage, 'tone': 'warning'}

    @api.model
    def _lead_next_activity(self, lead):
        if not lead.activity_date_deadline:
            return {'text': self.env._("No follow-up"), 'tone': 'muted'}
        label = lead.activity_summary or lead.activity_type_id.display_name or self.env._("Activity")
        return {'text': label, 'tone': ACTIVITY_TONES.get(lead.activity_state, ''),
                'sub': format_date(self.env, lead.activity_date_deadline)}

    @api.model
    def _table_tracking_leads(self, period, params):
        Lead = self._leads()
        domain = self._tracking_domain(period, params)
        total = Lead.search_count(domain)
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(params['page'], pages)
        leads = Lead.search(domain, order='create_date desc, id desc', limit=PAGE_SIZE,
                            offset=(page - 1) * PAGE_SIZE)
        mediums = self._source_mediums()
        first = self._first_stage()
        unassigned = self.env._("Unassigned")
        rows = []
        for lead in leads:
            source, source_sub = self._lead_source(lead, mediums)
            created = fields.Datetime.context_timestamp(lead, lead.create_date).date()
            actions = ['open', 'activities'] + (['assign'] if lead.has_access('write') else [])
            rows.append({
                'lead': lead.name,
                'email': lead.email_from or '-',
                'phone': lead.phone or '-',
                'source': {'text': source, 'sub': source_sub},
                'created': format_date(self.env, created),
                'status': self._lead_status(lead, first),
                'assigned': ({'text': lead.user_id.display_name} if lead.user_id
                             else {'text': unassigned, 'tone': 'muted'}),
                'next_activity': self._lead_next_activity(lead),
                'actions': '',
                '_record': {'model': 'crm.lead', 'id': lead.id, 'name': lead.name, 'user_id': lead.user_id.id},
                '_actions': actions,
            })
        return {
            'columns': [
                {'key': 'lead', 'label': self.env._("Lead Name"), 'type': 'text'},
                {'key': 'email', 'label': self.env._("Email"), 'type': 'text'},
                {'key': 'phone', 'label': self.env._("Phone"), 'type': 'text'},
                {'key': 'source', 'label': self.env._("Lead Source"), 'type': 'text'},
                {'key': 'created', 'label': self.env._("Created Date"), 'type': 'text'},
                {'key': 'status', 'label': self.env._("Status"), 'type': 'badge'},
                {'key': 'assigned', 'label': self.env._("Assigned To"), 'type': 'text'},
                {'key': 'next_activity', 'label': self.env._("Next Activity"), 'type': 'text'},
                {'key': 'actions', 'label': self.env._("Actions"), 'type': 'actions'},
            ],
            'rows': rows,
            'pagination': {'total': total, 'page': page, 'page_size': PAGE_SIZE},
        }
