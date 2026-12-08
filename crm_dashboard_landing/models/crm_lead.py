# -*- coding: utf-8 -*-
"""ORM versions of the crm_dashboard methods that read crm.lead with raw SQL.

The vendor queries ignore record rules and company restrictions, so every user saw
figures computed from all leads of all companies. These overrides return the same
data structures, computed only from the leads the current user may read.
"""
from dateutil.relativedelta import relativedelta

from odoo import api, models
from odoo.addons.crm_dashboard.models.crm_lead import get_period_start_date


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    def _dashboard_group_names(self, start_date, field_name):
        groups = self._read_group(
            [('create_date', '>=', start_date), (field_name, '!=', False)],
            [field_name], ['__count'])
        return [[count for _rec, count in groups], [rec.name for rec, _count in groups]]

    @api.model
    def get_crm_activities(self, period):
        """Sales Activity Pie: activities of the accessible leads, by type."""
        leads = self.search([('create_date', '>=', get_period_start_date(period))])
        if not leads:
            return [[], []]
        groups = self.env['mail.activity']._read_group(
            [('res_model', '=', 'crm.lead'), ('res_id', 'in', leads.ids),
             ('activity_type_id', '!=', False)],
            ['activity_type_id'], ['__count'])
        return [[count for _type, count in groups], [act_type.name for act_type, _count in groups]]

    @api.model
    def get_the_campaign_pie(self, period):
        return self._dashboard_group_names(get_period_start_date(period), 'campaign_id')

    @api.model
    def get_the_source_pie(self, period):
        return self._dashboard_group_names(get_period_start_date(period), 'source_id')

    @api.model
    def get_the_medium_pie(self, period):
        return self._dashboard_group_names(get_period_start_date(period), 'medium_id')

    @api.model
    def get_total_lost_crm(self, period):
        """Lost leads/opportunities per month (same month buckets as the vendor)."""
        start_date = get_period_start_date(period)
        num_months = {'year': 12, 'quarter': 3}.get(period, 1)
        month_dict = {(start_date + relativedelta(months=i)).strftime('%B'): 0 for i in range(num_months)}
        groups = self.with_context(active_test=False)._read_group(
            [('probability', '=', 0), ('active', '=', False), ('create_date', '>=', start_date)],
            ['create_date:month'], ['__count'])
        for month_start, count in groups:
            name = month_start.strftime('%B')
            if name in month_dict:
                month_dict[name] += count
        return {'month': list(month_dict), 'count': list(month_dict.values())}

    @api.model
    def get_top_country_revenue(self, period):
        """Top 10 countries by expected revenue of the accessible leads."""
        groups = self._read_group(
            [('country_id', '!=', False)], ['country_id'], ['expected_revenue:sum'],
            order='expected_revenue:sum desc', limit=10)
        symbol = self.env.company.currency_id.symbol
        return {'country_revenue': [[country.name, total, symbol] for country, total in groups]}

    @api.model
    def get_top_country_count(self, period):
        """Top 10 countries by number of accessible leads."""
        groups = self._read_group(
            [('country_id', '!=', False)], ['country_id'], ['__count'],
            order='__count desc', limit=10)
        return {'country_count': [[country.name, count] for country, count in groups]}
