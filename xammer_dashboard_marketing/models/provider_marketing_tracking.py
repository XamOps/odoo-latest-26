# -*- coding: utf-8 -*-
"""Lead tracking metrics of the Marketing provider: where Marketing leads come from, their CRM
stage, their owner and their next follow-up.

Every metric starts from the same Marketing lead rule as the rest of the provider
(``_marketing_domain``: the lead's UTM medium is flagged as a Marketing source), then applies the
same filters (period, source, stage, assignee, unassigned, search). So the cards, charts and the
table always describe the same leads, and they match the Overview for the same period.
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
# Mediums the "Website Leads" and "Website Chatbot Leads" cards count. They still have to be
# flagged as Marketing sources to count at all.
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
            # Only a configured Marketing source can be selected.
            if whole(raw['source']) not in self._marketing_medium_ids():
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
        mediums = self.env['utm.medium'].sudo().browse(self._marketing_medium_ids()).sorted('name')
        stages = self.env['crm.stage'].search([], order='sequence, id')
        owners = self._leads()._read_group(self._marketing_leads([('user_id', '!=', False)]), ['user_id'],
                                           ['__count'], order='user_id', limit=ASSIGNEE_OPTIONS)
        return [
            {'name': 'q', 'type': 'search', 'label': self.env._("Search"),
             'placeholder': self.env._("Search name, email or phone")},
            {'name': 'source', 'type': 'select', 'label': self.env._("Marketing source"),
             'all_label': self.env._("All Marketing sources"),
             'options': [{'value': medium.id, 'label': medium.name} for medium in mediums]},
            {'name': 'stage_id', 'type': 'select', 'label': self.env._("CRM status"),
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
    def _tracking_base(self, params, source=None):
        """Marketing leads with every filter except the period. ``source`` (website | chatbot) adds a
        fixed medium on top, for the per-source cards."""
        domain = self._marketing_leads()
        if params.get('source'):
            domain.append(('medium_id', '=', params['source']))
        if source:
            medium = self._source_mediums()[source]
            domain.append(('medium_id', '=', medium) if medium else ('id', '=', 0))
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
        return self._period_domain(period, previous) + self._tracking_base(params, source) + (extra or [])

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
    def _tracking_count_kpi(self, period, params, name, hint, icon, source=None, extra=None, trend=True):
        Lead = self._leads()
        domain = self._tracking_domain(period, params, source, extra)
        current = Lead.search_count(domain)
        change = None
        if trend:
            previous = Lead.search_count(self._tracking_domain(period, params, source, extra, previous=True))
            change = self._trend(current, previous)
        data = self._kpi(current, hint, icon, change, period=period)
        data['records'] = self._records(name, domain)
        return data

    @api.model
    def _kpi_tracking_total(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Marketing Leads"),
                                        self.env._("Created in the period"), 'fa-bullseye')

    @api.model
    def _kpi_tracking_website(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Website Leads"),
                                        self.env._("From website forms"), 'fa-globe', source='website')

    @api.model
    def _kpi_tracking_chatbot(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Website Chatbot Leads"),
                                        self.env._("From the website chatbot"), 'fa-comments', source='chatbot')

    @api.model
    def _kpi_tracking_unassigned(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Unassigned Leads"),
                                        self.env._("No salesperson yet"), 'fa-user-times',
                                        extra=[('user_id', '=', False)], trend=False)

    @api.model
    def _kpi_tracking_in_progress(self, period, params):
        first = self._first_stage()
        extra = [('won_status', '=', 'pending')] + ([('stage_id', '!=', first.id)] if first else [])
        return self._tracking_count_kpi(period, params, self.env._("Leads In Progress"),
                                        self.env._("Open, past the first stage"), 'fa-hourglass-half',
                                        extra=extra, trend=False)

    @api.model
    def _kpi_tracking_converted(self, period, params):
        return self._tracking_count_kpi(period, params, self.env._("Converted Leads"),
                                        self.env._("Marked won"), 'fa-trophy', extra=[('won_status', '=', 'won')])

    # ------------------------------------------------------------------ charts
    @api.model
    def _chart_tracking_by_source(self, period, params):
        return self._source_distribution(self._tracking_domain(period, params), self.env._("Marketing leads"))

    @api.model
    def _chart_tracking_by_stage(self, period, params):
        return self._status_distribution(self._tracking_domain(period, params), self.env._("Marketing leads"))

    @api.model
    def _chart_tracking_by_assignee(self, period, params):
        domain = self._tracking_domain(period, params)
        groups = self._leads()._read_group(domain, ['user_id'], ['__count'], order='__count desc',
                                           limit=ASSIGNEE_LIMIT)
        if not groups:
            return {'chart_type': 'bar', 'labels': [], 'datasets': []}
        labels = [user.display_name or self.env._("Unassigned") for user, _count in groups]
        return {
            'chart_type': 'bar',
            'labels': labels,
            'datasets': [{'label': self.env._("Leads"), 'data': [count for _user, count in groups]}],
            'segments': [self._records('%s: %s' % (self.env._("Marketing leads"), label),
                                       domain + [('user_id', '=', user.id or False)])
                         for (user, _count), label in zip(groups, labels)],
        }

    @api.model
    def _chart_tracking_over_time(self, period, params):
        """One series per Marketing source that has leads in the selection; no empty series."""
        Lead = self._leads()
        base = self._tracking_base(params)
        present = Lead._read_group(self._period_domain(period) + base, ['medium_id'], ['__count'],
                                   order='__count desc')
        datasets = [{'label': medium.display_name,
                     'data': self._series(Lead, 'create_date', base + [('medium_id', '=', medium.id)], period)}
                    for medium, _count in present if medium]
        return self._time_chart(period, datasets)

    # ------------------------------------------------------------------ table
    @api.model
    def _lead_source(self, lead):
        """(Marketing source, detail): the lead's medium, and its UTM source when it has one."""
        return lead.medium_id.display_name or '', lead.source_id.display_name or ''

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
        first = self._first_stage()
        unassigned = self.env._("Unassigned")
        rows = []
        for lead in leads:
            source, source_sub = self._lead_source(lead)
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
                {'key': 'status', 'label': self.env._("CRM Status"), 'type': 'badge'},
                {'key': 'assigned', 'label': self.env._("Assigned To"), 'type': 'text'},
                {'key': 'next_activity', 'label': self.env._("Next Activity"), 'type': 'text'},
                {'key': 'actions', 'label': self.env._("Actions"), 'type': 'actions'},
            ],
            'rows': rows,
            'pagination': {'total': total, 'page': page, 'page_size': PAGE_SIZE},
        }
