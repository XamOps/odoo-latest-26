# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestCrmProDashboardData(TransactionCase):
    """crm.lead.get_crm_pro_dashboard: values, period filter and record rules."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def user(login, group):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.link(cls.env.ref(group).id)],
            })
        cls.salesman = user('pro_salesman', 'sales_team.group_sale_salesman')
        cls.other = user('pro_other', 'sales_team.group_sale_salesman')
        cls.manager = user('pro_manager', 'sales_team.group_sale_manager')
        cls.team = cls.env['crm.team'].create({'name': 'Pro Dashboard Team'})
        cls.source = cls.env['utm.source'].create({'name': 'Pro source'})

        Lead = cls.env['crm.lead']
        base = {'team_id': cls.team.id}
        cls.lead_mine = Lead.create({**base, 'name': 'Lead mine', 'type': 'lead', 'user_id': cls.salesman.id,
                                     'source_id': cls.source.id})
        cls.lead_other = Lead.create({**base, 'name': 'Lead other', 'type': 'lead', 'user_id': cls.other.id})
        cls.opp_mine = Lead.create({**base, 'name': 'Opp mine', 'type': 'opportunity', 'user_id': cls.salesman.id,
                                    'expected_revenue': 1000})
        cls.opp_other = Lead.create({**base, 'name': 'Opp other', 'type': 'opportunity', 'user_id': cls.other.id,
                                     'expected_revenue': 5000})
        cls.won_mine = Lead.create({**base, 'name': 'Won mine', 'type': 'opportunity', 'user_id': cls.salesman.id,
                                    'expected_revenue': 300})
        cls.won_mine.action_set_won()
        cls.lost_other = Lead.create({**base, 'name': 'Lost other', 'type': 'opportunity',
                                      'user_id': cls.other.id, 'expected_revenue': 700})
        cls.lost_other.action_set_lost()
        today = fields.Date.today()
        cls.opp_mine.activity_schedule('mail.mail_activity_data_todo', date_deadline=today + timedelta(days=2),
                                       user_id=cls.salesman.id, summary='Call back')
        cls.opp_other.activity_schedule('mail.mail_activity_data_todo', date_deadline=today - timedelta(days=1),
                                        user_id=cls.other.id)
        cls.filters = {'team_id': cls.team.id, 'date_from': fields.Date.to_string(today.replace(month=1, day=1)),
                       'date_to': fields.Date.to_string(today)}

    def _data(self, user, **filters):
        return self.env['crm.lead'].with_user(user).get_crm_pro_dashboard({**self.filters, **filters})

    @staticmethod
    def _kpis(data):
        return {key: kpi['value'] for key, kpi in data['kpis'].items()}

    def test_kpis_manager(self):
        data = self._data(self.manager)
        self.assertEqual(self._kpis(data), {
            'total_leads': 2, 'new_leads': 2, 'opportunities': 3, 'won': 1, 'lost': 1,
            'expected_revenue': 6000.0, 'won_revenue': 300.0, 'conversion_rate': 50.0,
        })
        self.assertEqual(data['currency_id'], self.env.company.currency_id.id)

    def test_kpis_salesperson_respect_record_rules(self):
        data = self._data(self.salesman)
        self.assertEqual(self._kpis(data), {
            'total_leads': 1, 'new_leads': 1, 'opportunities': 2, 'won': 1, 'lost': 0,
            'expected_revenue': 1000.0, 'won_revenue': 300.0, 'conversion_rate': 100.0,
        })
        ids = {r['id'] for key in ('recent_leads', 'recent_opportunities', 'recent_won') for r in data['tables'][key]}
        self.assertEqual(ids, {self.lead_mine.id, self.opp_mine.id, self.won_mine.id})
        self.assertEqual([a['res_id'] for a in data['tables']['upcoming_activities']], [self.opp_mine.id])
        self.assertEqual(data['charts']['activity_status']['datasets'][0]['data'], [0, 0, 1])
        self.assertNotIn(self.other.name, [u['name'] for u in data['options']['users']])
        self.assertNotIn(self.other.name, [r['name'] for r in data['tables']['top_salespersons']])

    def test_kpi_domains_open_the_same_records(self):
        data = self._data(self.manager)
        Lead = self.env['crm.lead'].with_user(self.manager)
        for key in ('total_leads', 'new_leads', 'opportunities', 'won', 'lost'):
            kpi = data['kpis'][key]
            count = Lead.with_context(**kpi.get('context', {})).search_count(kpi['domain'])
            self.assertEqual(count, kpi['value'], key)

    def test_period_filter(self):
        last_year = date.today().year - 1
        data = self._data(self.manager, date_from='%s-01-01' % last_year, date_to='%s-12-31' % last_year)
        kpis = self._kpis(data)
        self.assertEqual(kpis['total_leads'], 2)  # open leads are not limited to the period
        for key in ('new_leads', 'opportunities', 'won', 'lost', 'expected_revenue', 'won_revenue', 'conversion_rate'):
            self.assertFalse(kpis[key], key)
        self.assertFalse(data['tables']['recent_opportunities'])
        self.assertEqual(data['range'], {'date_from': '%s-01-01' % last_year, 'date_to': '%s-12-31' % last_year})
        with self.assertRaises(UserError):
            self._data(self.manager, date_from='2026-02-01', date_to='2026-01-01')

    def test_charts_and_tables_use_real_records(self):
        data = self._data(self.manager)
        charts, tables = data['charts'], data['tables']
        stage_counts = next(d for d in charts['opportunities_by_stage']['datasets'] if d['key'] == 'count')['data']
        self.assertEqual(sum(stage_counts), 2)  # the two open opportunities
        self.assertEqual(sum(charts['monthly_leads']['datasets'][0]['data']), 6)  # all created, lost included
        won, lost = charts['won_lost']['datasets']
        self.assertEqual((sum(won['data']), sum(lost['data'])), (1, 1))
        self.assertEqual(sum(charts['revenue_trend']['datasets'][0]['data']), 300)
        self.assertEqual(charts['lead_sources']['labels'], [self.source.name])
        self.assertEqual(charts['activity_status']['datasets'][0]['data'], [1, 0, 1])
        self.assertEqual([r['id'] for r in tables['recent_won']], [self.won_mine.id])
        top = {r['name']: r for r in tables['top_salespersons']}
        self.assertEqual((top[self.salesman.name]['won_count'], top[self.salesman.name]['won_revenue']), (1, 300))
        self.assertEqual(top[self.other.name]['lost_count'], 1)
        self.assertEqual([r['name'] for r in tables['sales_teams']], [self.team.name])

    def test_salesperson_filter(self):
        data = self._data(self.manager, user_id=self.other.id)
        self.assertEqual(self._kpis(data)['opportunities'], 1)
        self.assertEqual(self._kpis(data)['lost'], 1)
        self.assertEqual({r['id'] for r in data['tables']['recent_opportunities']}, {self.opp_other.id})

    def test_other_company_excluded(self):
        company = self.env['res.company'].create({'name': 'Pro Other Co'})
        self.env['crm.lead'].create({'name': 'Foreign', 'type': 'opportunity', 'company_id': company.id,
                                     'team_id': self.team.id, 'expected_revenue': 99999})
        self.manager.write({'company_ids': [Command.link(company.id)]})
        data = self.env['crm.lead'].with_user(self.manager).with_context(
            allowed_company_ids=self.env.company.ids).get_crm_pro_dashboard(self.filters)
        self.assertEqual(self._kpis(data)['expected_revenue'], 6000.0)
