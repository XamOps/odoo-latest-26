# -*- coding: utf-8 -*-
"""Data provider of the professional CRM dashboard (frontend: static/src/dashboard).

Everything is read through the ORM as the current user, so record rules and the
allowed companies of the request apply. No sudo, no raw SQL.

Period semantics (local dates of the user, end date included):
* new leads / opportunities / charts by creation: ``create_date`` in the period
* won / lost / revenue / conversion: ``date_closed`` in the period
* total leads: all open leads (not limited to the period)
"""
from datetime import date, datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

TABLE_LIMIT = 100
TOP_LIMIT = 10
MAX_MONTHS = 36


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # ------------------------------------------------------------------
    # filters
    # ------------------------------------------------------------------
    @api.model
    def _pro_dashboard_range(self, filters):
        today = fields.Date.context_today(self)
        try:
            date_from = fields.Date.to_date(filters.get('date_from')) or today.replace(month=1, day=1)
            date_to = fields.Date.to_date(filters.get('date_to')) or today
        except ValueError as exc:
            raise UserError(_("Invalid date in the dashboard filter.")) from exc
        if date_from > date_to:
            raise UserError(_("The start date must be before the end date."))
        return date_from, date_to

    @api.model
    def _pro_dashboard_utc(self, day):
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        return tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _pro_dashboard_scope(self, filters):
        scope = []
        for key, field in (('team_id', 'team_id'), ('user_id', 'user_id')):
            value = filters.get(key)
            if value:
                scope.append((field, '=', int(value)))
        return scope

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _pro_months(date_from, date_to):
        months, current = [], date_from.replace(day=1)
        while current <= date_to and len(months) < MAX_MONTHS:
            months.append(current)
            current += relativedelta(months=1)
        return months

    @staticmethod
    def _pro_month_key(value):
        return (value.year, value.month) if value else None

    def _pro_monthly(self, model, domain, groupby_field, aggregate, months):
        groups = model._read_group(domain, ['%s:month' % groupby_field], [aggregate])
        values = {self._pro_month_key(month): total or 0 for month, total in groups}
        return [values.get((m.year, m.month), 0) for m in months]

    @staticmethod
    def _pro_name(record, fallback):
        return record.display_name if record else fallback

    @staticmethod
    def _pro_dt(value):
        return fields.Datetime.to_string(value) if value else False

    # ------------------------------------------------------------------
    # main entry point (called by the dashboard)
    # ------------------------------------------------------------------
    @api.model
    def get_crm_pro_dashboard(self, filters=None):
        filters = filters or {}
        date_from, date_to = self._pro_dashboard_range(filters)
        start, end = self._pro_dashboard_utc(date_from), self._pro_dashboard_utc(date_to + timedelta(days=1))
        scope = self._pro_dashboard_scope(filters)
        created = [('create_date', '>=', start), ('create_date', '<', end)]
        closed = [('date_closed', '>=', start), ('date_closed', '<', end)]

        Lead = self
        LeadAll = self.with_context(active_test=False)
        lost_ctx = {'active_test': False}

        dom = {
            'total_leads': scope + [('type', '=', 'lead')],
            'new_leads': scope + [('type', '=', 'lead')] + created,
            'opportunities': scope + [('type', '=', 'opportunity')] + created,
            'open_opportunities': scope + [('type', '=', 'opportunity'), ('won_status', '=', 'pending')] + created,
            'won': scope + [('won_status', '=', 'won')] + closed,
            'lost': scope + [('won_status', '=', 'lost')] + closed,
            'closed': scope + [('won_status', 'in', ('won', 'lost'))] + closed,
        }

        def total(model, domain, field='expected_revenue'):
            return model._read_group(domain, [], ['%s:sum' % field])[0][0] or 0.0

        won_count = Lead.search_count(dom['won'])
        lost_count = LeadAll.search_count(dom['lost'])
        closed_count = won_count + lost_count
        kpis = {
            'total_leads': {'value': Lead.search_count(dom['total_leads']), 'domain': dom['total_leads']},
            'new_leads': {'value': Lead.search_count(dom['new_leads']), 'domain': dom['new_leads']},
            'opportunities': {'value': Lead.search_count(dom['opportunities']), 'domain': dom['opportunities']},
            'won': {'value': won_count, 'domain': dom['won']},
            'lost': {'value': lost_count, 'domain': dom['lost'], 'context': lost_ctx},
            'expected_revenue': {'value': total(Lead, dom['open_opportunities']),
                                 'domain': dom['open_opportunities']},
            'won_revenue': {'value': total(Lead, dom['won']), 'domain': dom['won']},
            'conversion_rate': {'value': round(100.0 * won_count / closed_count, 1) if closed_count else 0.0,
                                'domain': dom['closed'], 'context': lost_ctx},
        }

        months = self._pro_months(date_from, date_to)
        month_labels = [m.strftime('%b %Y') for m in months]

        def by_stage(domain):
            groups = Lead._read_group(domain, ['stage_id'], ['__count', 'expected_revenue:sum'])
            groups.sort(key=lambda g: (g[0].sequence if g[0] else 10 ** 6, g[0].id or 0))
            return {
                'labels': [self._pro_name(stage, _('No stage')) for stage, _c, _s in groups],
                'datasets': [
                    {'key': 'count', 'label': _('Count'), 'data': [c for _st, c, _s in groups]},
                    {'key': 'revenue', 'label': _('Expected revenue'), 'data': [s or 0 for _st, _c, s in groups]},
                ],
            }

        def by_person(field, limit=None):
            won = {rec: (count, revenue or 0) for rec, count, revenue in Lead._read_group(
                dom['won'], [field], ['__count', 'expected_revenue:sum'])}
            lost = dict(LeadAll._read_group(dom['lost'], [field], ['__count']))
            pipe = {rec: (count, revenue or 0) for rec, count, revenue in Lead._read_group(
                dom['open_opportunities'], [field], ['__count', 'expected_revenue:sum'])}
            rows = []
            for rec in set(won) | set(lost) | set(pipe):
                w_count, w_rev = won.get(rec, (0, 0.0))
                l_count = lost.get(rec, 0)
                p_count, p_rev = pipe.get(rec, (0, 0.0))
                rows.append({
                    'id': rec.id or False,
                    'name': self._pro_name(rec, _('Unassigned') if field == 'user_id' else _('No team')),
                    'won_count': w_count, 'won_revenue': w_rev, 'lost_count': l_count,
                    'open_count': p_count, 'pipeline_revenue': p_rev,
                    'win_rate': round(100.0 * w_count / (w_count + l_count), 1) if (w_count + l_count) else 0.0,
                })
            rows.sort(key=lambda r: (-r['won_revenue'], -r['won_count'], -r['pipeline_revenue'], r['name']))
            return rows[:limit] if limit else rows

        salespersons = by_person('user_id')
        teams = by_person('team_id')
        top_sales = salespersons[:TOP_LIMIT]

        source_groups = Lead._read_group(scope + created + [('source_id', '!=', False)], ['source_id'], ['__count'])
        source_groups.sort(key=lambda g: -g[1])

        # activities on the leads the user can read (record rules applied by _search)
        today = fields.Date.context_today(self)
        lead_query = Lead._search(scope)
        Activity = self.env['mail.activity']
        act_base = [('res_model', '=', 'crm.lead'), ('res_id', 'in', lead_query)]
        activity_status = {
            'overdue': Activity.search_count(act_base + [('date_deadline', '<', today)]),
            'today': Activity.search_count(act_base + [('date_deadline', '=', today)]),
            'planned': Activity.search_count(act_base + [('date_deadline', '>', today)]),
        }

        charts = {
            'leads_by_stage': by_stage(dom['new_leads']),
            'opportunities_by_stage': by_stage(dom['open_opportunities']),
            'monthly_leads': {'labels': month_labels, 'datasets': [{
                'key': 'leads', 'label': _('Created'),
                'data': self._pro_monthly(LeadAll, scope + created, 'create_date', '__count', months)}]},
            'won_lost': {'labels': month_labels, 'datasets': [
                {'key': 'won', 'label': _('Won'),
                 'data': self._pro_monthly(Lead, dom['won'], 'date_closed', '__count', months)},
                {'key': 'lost', 'label': _('Lost'),
                 'data': self._pro_monthly(LeadAll, dom['lost'], 'date_closed', '__count', months)}]},
            'revenue_trend': {'labels': month_labels, 'datasets': [{
                'key': 'won_revenue', 'label': _('Won revenue'),
                'data': self._pro_monthly(Lead, dom['won'], 'date_closed', 'expected_revenue:sum', months)}]},
            'salesperson_performance': {'labels': [r['name'] for r in top_sales], 'datasets': [
                {'key': 'won_revenue', 'label': _('Won revenue'), 'data': [r['won_revenue'] for r in top_sales]},
                {'key': 'pipeline_revenue', 'label': _('Open pipeline'),
                 'data': [r['pipeline_revenue'] for r in top_sales]}]},
            'team_performance': {'labels': [r['name'] for r in teams], 'datasets': [
                {'key': 'won_revenue', 'label': _('Won revenue'), 'data': [r['won_revenue'] for r in teams]},
                {'key': 'pipeline_revenue', 'label': _('Open pipeline'),
                 'data': [r['pipeline_revenue'] for r in teams]}]},
            'lead_sources': {'labels': [s.display_name for s, _c in source_groups],
                             'datasets': [{'key': 'leads', 'label': _('Leads'),
                                           'data': [c for _s, c in source_groups]}]},
            'activity_status': {'labels': [_('Overdue'), _('Today'), _('Planned')], 'datasets': [{
                'key': 'activities', 'label': _('Activities'),
                'data': [activity_status['overdue'], activity_status['today'], activity_status['planned']]}]},
        }

        def lead_rows(domain, model, order):
            rows = []
            for lead in model.search(domain, order=order, limit=TABLE_LIMIT):
                rows.append({
                    'id': lead.id,
                    'name': lead.name,
                    'customer': lead.partner_id.display_name or lead.partner_name or lead.contact_name or '',
                    'email': lead.email_from or '',
                    'salesperson': lead.user_id.name or '',
                    'team': lead.team_id.name or '',
                    'stage': lead.stage_id.name or '',
                    'source': lead.source_id.name or '',
                    'expected_revenue': lead.expected_revenue,
                    'probability': lead.probability,
                    'create_date': self._pro_dt(lead.create_date),
                    'date_closed': self._pro_dt(lead.date_closed),
                })
            return rows

        activities = []
        for act in Activity.search(act_base + [('date_deadline', '>=', today)],
                                   order='date_deadline asc, id asc', limit=TABLE_LIMIT):
            activities.append({
                'id': act.id,
                'res_id': act.res_id,
                'record': act.res_name or '',
                'activity_type': act.activity_type_id.name or '',
                'summary': act.summary or '',
                'assigned': act.user_id.name or '',
                'date_deadline': fields.Date.to_string(act.date_deadline),
                'state': 'today' if act.date_deadline == today else 'planned',
            })

        tables = {
            'recent_leads': lead_rows(dom['new_leads'], Lead, 'create_date desc, id desc'),
            'recent_opportunities': lead_rows(dom['opportunities'], Lead, 'create_date desc, id desc'),
            'recent_won': lead_rows(dom['won'], Lead, 'date_closed desc, id desc'),
            'upcoming_activities': activities,
            'top_salespersons': top_sales,
            'sales_teams': teams,
        }

        # filter options, limited to what the user can see
        team_options = self.env['crm.team'].search_read([], ['name'], order='sequence, name')
        user_options = [{'id': user.id, 'name': user.name}
                        for user, _count in Lead._read_group([('user_id', '!=', False)], ['user_id'], ['__count'])]
        user_options.sort(key=lambda u: u['name'])

        company = self.env.company
        return {
            'range': {'date_from': fields.Date.to_string(date_from), 'date_to': fields.Date.to_string(date_to)},
            'currency_id': company.currency_id.id,
            'kpis': kpis,
            'charts': charts,
            'tables': tables,
            'options': {'teams': team_options, 'users': user_options},
        }
