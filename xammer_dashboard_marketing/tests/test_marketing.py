# -*- coding: utf-8 -*-
import json
from datetime import date
from uuid import uuid4

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MARCH = {'date_from': date(2025, 3, 1), 'date_to': date(2025, 3, 31)}
# 23 widgets in total; the 3 of the Website section are held back while it is Coming soon.
EXPECTED_WIDGETS = 20
WEBSITE_WIDGETS = 3


@tagged('post_install', '-at_install')
class TestMarketingDashboard(TransactionCase):
    """Figures are checked against records created here, in a period (March 2025) with no other data."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group = cls.env.ref

        def make_user(login, *xmlids):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.set([group(x).id for x in xmlids])],
            })

        marketing = 'xammer_dashboard_marketing.group_marketing_dashboard'
        cls.marketer = make_user('mk_all', marketing, 'sales_team.group_sale_salesman_all_leads',
                                 'website.group_website_designer')
        cls.marketer_own = make_user('mk_own', marketing, 'sales_team.group_sale_salesman',
                                     'website.group_website_designer')
        cls.marketer_norights = make_user('mk_norights', marketing)
        cls.marketer_nosite = make_user('mk_nosite', marketing, 'sales_team.group_sale_salesman_all_leads')
        cls.sales_only = make_user('mk_sales', 'xammer_dashboard.group_dashboard_user',
                                   'sales_team.group_sale_salesman_all_leads')
        cls.admin_user = make_user('mk_admin', 'xammer_dashboard.group_dashboard_admin',
                                   'sales_team.group_sale_manager', 'website.group_website_designer')

        Lead = cls.env['crm.lead'].with_context(active_test=False)
        ref = cls.env.ref
        cls.website = ref('utm.utm_medium_website')
        cls.campaign = ref('xammer_dashboard_marketing.utm_medium_marketing_campaign')
        cls.manual_mk = ref('xammer_dashboard_marketing.utm_medium_marketing_manual_entry')
        cls.sales_manual = ref('xammer_dashboard_marketing.utm_medium_sales_manual_entry')
        cls.stage_second = cls.env['crm.stage'].search([], order='sequence, id')[1]
        cls.src_web = cls.env['utm.source'].create({'name': 'MK Web'})
        cls.src_event = cls.env['utm.source'].create({'name': 'MK Event'})
        web, campaign = cls.website.id, cls.campaign.id
        cls.lead_pending = Lead.create({'name': 'L pending', 'type': 'lead', 'source_id': cls.src_web.id,
                                        'medium_id': web, 'user_id': cls.marketer_own.id})
        # Second stage: qualified (moved past the first stage) but not won.
        cls.opp_pending = Lead.create({'name': 'O pending', 'type': 'opportunity', 'source_id': cls.src_web.id,
                                       'medium_id': web, 'stage_id': cls.stage_second.id})
        cls.opp_won = Lead.create({'name': 'O won', 'type': 'opportunity', 'source_id': cls.src_event.id,
                                   'medium_id': campaign})
        cls.opp_won.action_set_won()
        cls.opp_lost = Lead.create({'name': 'O lost', 'type': 'opportunity', 'medium_id': cls.manual_mk.id})
        cls.opp_lost.action_set_lost()
        cls.feb_1 = Lead.create({'name': 'F1', 'type': 'lead', 'medium_id': web})
        cls.feb_2 = Lead.create({'name': 'F2', 'type': 'lead', 'medium_id': web})
        cls.april = Lead.create({'name': 'Apr', 'type': 'lead', 'medium_id': web})
        # Not Marketing: a Sales manual entry and an untracked lead, both in March and unassigned.
        cls.sales_lead = Lead.create({'name': 'Sales call', 'type': 'opportunity', 'medium_id': cls.sales_manual.id})
        cls.untracked = Lead.create({'name': 'Untracked', 'type': 'opportunity', 'stage_id': cls.stage_second.id})
        dates = {
            cls.lead_pending: '2025-03-03 10:00:00', cls.opp_pending: '2025-03-10 10:00:00',
            cls.opp_won: '2025-03-20 10:00:00', cls.opp_lost: '2025-03-25 10:00:00',
            cls.feb_1: '2025-02-10 10:00:00', cls.feb_2: '2025-02-11 10:00:00',
            cls.april: '2025-04-02 10:00:00',
            cls.sales_lead: '2025-03-12 10:00:00', cls.untracked: '2025-03-13 10:00:00',
        }
        for lead, value in dates.items():
            cls.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE id = %s", (value, lead.id))

        # Website traffic: 2 visitors in March (one with 3 page views), 1 in February.
        Visitor = cls.env['website.visitor'].sudo()
        cls.visitors = Visitor.create([{'access_token': uuid4().hex} for _i in range(3)])
        for visitor, value in zip(cls.visitors, ('2025-03-05 09:00:00', '2025-03-06 09:00:00', '2025-02-05 09:00:00')):
            cls.env.cr.execute("UPDATE website_visitor SET create_date = %s WHERE id = %s", (value, visitor.id))
        tracks = cls.env['website.track'].sudo().create(
            [{'visitor_id': cls.visitors[0].id, 'url': '/a', 'visit_datetime': '2025-03-05 09:00:00'},
             {'visitor_id': cls.visitors[0].id, 'url': '/b', 'visit_datetime': '2025-03-05 09:05:00'},
             {'visitor_id': cls.visitors[1].id, 'url': '/c', 'visit_datetime': '2025-03-06 09:00:00'},
             {'visitor_id': cls.visitors[2].id, 'url': '/d', 'visit_datetime': '2025-02-05 09:00:00'}])
        assert len(tracks) == 4
        cls.env.invalidate_all()

        cls.dashboard = cls.env.ref('xammer_dashboard_marketing.marketing_dashboard')

    # ------------------------------------------------------------------ helpers
    def _data(self, user, widget_type, metric, filters=None, **config):
        widget = self.env['xammer.dashboard.widget'].sudo().new({
            'name': metric, 'widget_type': widget_type, 'provider': 'marketing',
            'config': json.dumps({'metric': metric, **config}),
        })
        payload = widget.with_user(user)._get_payload(
            {'date_from': (filters or MARCH)['date_from'], 'date_to': (filters or MARCH)['date_to']})
        return payload

    def _ok(self, user, widget_type, metric, filters=None, **config):
        payload = self._data(user, widget_type, metric, filters, **config)
        self.assertFalse(payload['error'], payload['error'])
        return payload['data']

    # ------------------------------------------------------------------ KPIs vs records
    def test_kpi_values_match_records(self):
        kpi = lambda metric: self._ok(self.marketer, 'kpi', metric)  # noqa: E731
        self.assertEqual(kpi('leads_new')['value'], 4)
        self.assertEqual(kpi('leads_total')['value'], 6, "March leads + the 2 February leads, no April lead")
        self.assertEqual(kpi('leads_qualified')['value'], 2,
                         "Past the first stage: the second-stage lead and the won lead (not the lost one)")
        self.assertEqual(kpi('leads_converted')['value'], 1)
        self.assertEqual(kpi('conversion_rate')['value'], 25.0)
        self.assertEqual(kpi('leads_new')['trend'], 100.0, "4 now vs 2 in the previous 31 days")
        self.assertNotIn('trend', kpi('leads_converted'), "No baseline in the previous period")
        self.assertEqual(kpi('website_visitors')['value'], 2)
        self.assertEqual(kpi('website_visitors')['trend'], 100.0)
        self.assertEqual(kpi('website_page_views')['value'], 3)
        self.assertEqual(kpi('website_page_views')['trend'], 200.0)

    def test_date_filter(self):
        first_half = {'date_from': date(2025, 3, 1), 'date_to': date(2025, 3, 15)}
        self.assertEqual(self._ok(self.marketer, 'kpi', 'leads_new', first_half)['value'], 2)
        single_day = {'date_from': date(2025, 3, 20), 'date_to': date(2025, 3, 20)}
        self.assertEqual(self._ok(self.marketer, 'kpi', 'leads_new', single_day)['value'], 1)
        self.assertEqual(self._ok(self.marketer, 'kpi', 'website_page_views', first_half)['value'], 3)
        empty = {'date_from': date(2024, 1, 1), 'date_to': date(2024, 1, 31)}
        self.assertEqual(self._ok(self.marketer, 'kpi', 'leads_new', empty)['value'], 0)

    def test_conversion_rate_without_leads_is_not_a_number(self):
        empty = {'date_from': date(2024, 1, 1), 'date_to': date(2024, 1, 31)}
        self.assertIsNone(self._ok(self.marketer, 'kpi', 'conversion_rate', empty)['value'])

    # ------------------------------------------------------------------ charts and table
    def test_leads_over_time(self):
        chart = self._ok(self.marketer, 'chart', 'leads_over_time')
        self.assertEqual(len(chart['labels']), 31)
        new, converted = chart['datasets']
        self.assertEqual(sum(new['data']), 4)
        self.assertEqual(new['data'][2], 1, "3 March")
        self.assertEqual(sum(converted['data']), 1)
        self.assertEqual(converted['data'][19], 1, "20 March")

    def test_long_period_uses_monthly_buckets(self):
        chart = self._ok(self.marketer, 'chart', 'leads_over_time',
                         {'date_from': date(2025, 1, 15), 'date_to': date(2025, 4, 30)})
        self.assertEqual(len(chart['labels']), 4)
        self.assertEqual(chart['datasets'][0]['data'], [0, 2, 4, 1])

    def test_empty_period_charts_are_empty(self):
        empty = {'date_from': date(2024, 1, 1), 'date_to': date(2024, 1, 31)}
        for metric in ('leads_over_time', 'leads_by_source', 'lead_status', 'website_traffic'):
            with self.subTest(metric=metric):
                self.assertEqual(self._ok(self.marketer, 'chart', metric, empty)['labels'], [])
        self.assertEqual(self._ok(self.marketer, 'table', 'recent_leads', empty)['rows'], [])

    def test_leads_by_source(self):
        chart = self._ok(self.marketer, 'chart', 'leads_by_source')
        by_label = dict(zip(chart['labels'], chart['datasets'][0]['data']))
        self.assertEqual(by_label, {'Website': 2, 'Marketing Campaign': 1, 'Marketing Manual Entry': 1})
        self.assertEqual(chart['labels'][0], 'Website', "Largest source first")
        self.assertNotIn('Sales Manual Entry', by_label)
        self.assertEqual(len(chart['segments']), 3, "each bar opens its leads")

    def test_lead_status(self):
        chart = self._ok(self.marketer, 'chart', 'lead_status')
        by_label = dict(zip(chart['labels'], chart['datasets'][0]['data']))
        self.assertEqual(by_label.get('Lost'), 1)
        self.assertEqual(sum(by_label.values()), 4)
        self.assertEqual(chart['labels'][-1], 'Lost')

    def test_website_traffic(self):
        chart = self._ok(self.marketer, 'chart', 'website_traffic')
        visitors, views = chart['datasets']
        self.assertEqual((sum(visitors['data']), sum(views['data'])), (2, 3))

    def test_recent_leads_table(self):
        table = self._ok(self.marketer, 'table', 'recent_leads', limit=3)
        self.assertEqual([row['lead'] for row in table['rows']], ['O lost', 'O won', 'O pending'])
        self.assertEqual(table['rows'][0]['stage'], 'Lost')
        self.assertEqual(table['rows'][1]['source'], 'MK Event')
        self.assertEqual(table['rows'][1]['medium'], 'Marketing Campaign')
        self.assertEqual(len(self._ok(self.marketer, 'table', 'recent_leads')['rows']), 4)

    # ------------------------------------------------------------------ rights and rules
    def test_record_rules_apply(self):
        """A salesperson with own-documents rights only counts the leads assigned to them."""
        self.assertEqual(self._ok(self.marketer_own, 'kpi', 'leads_new')['value'], 1)
        self.assertEqual(self._ok(self.marketer, 'kpi', 'leads_new')['value'], 4)
        rows = self._ok(self.marketer_own, 'table', 'recent_leads')['rows']
        self.assertEqual([row['lead'] for row in rows], ['L pending'])

    def test_missing_underlying_rights_are_reported_not_bypassed(self):
        for widget_type, metric in (('kpi', 'leads_new'), ('chart', 'leads_by_source'),
                                    ('table', 'recent_leads'), ('kpi', 'website_visitors')):
            with self.subTest(metric=metric):
                payload = self._data(self.marketer_norights, widget_type, metric)
                self.assertIsNone(payload['data'])
                self.assertTrue(payload['error'])
        # Sales users may read visitors through website_crm; no website group is needed for them.
        self.assertFalse(self._data(self.marketer_nosite, 'kpi', 'website_visitors')['error'])

    def test_non_marketing_user_cannot_read_marketing_data(self):
        """Even with CRM rights, a widget in a shared dashboard does not serve marketing data."""
        payload = self._data(self.sales_only, 'kpi', 'leads_new')
        self.assertIsNone(payload['data'])
        self.assertTrue(payload['error'])

    def test_admin_can_read(self):
        self.assertEqual(self._ok(self.admin_user, 'kpi', 'leads_new')['value'], 4)

    # ------------------------------------------------------------------ dashboard visibility
    def test_dashboard_visibility(self):
        Dashboard = self.env['xammer.dashboard']
        for user, visible in ((self.marketer, True), (self.admin_user, True),
                              (self.sales_only, False)):
            with self.subTest(user=user.login):
                ids = {d['id'] for d in Dashboard.with_user(user).get_navigation()}
                self.assertEqual(self.dashboard.id in ids, visible)

    def test_unauthorized_rpc_and_direct_access(self):
        section = self.dashboard.section_ids[0]
        with self.assertRaises(AccessError):
            self.env['xammer.dashboard.section'].with_user(self.sales_only).get_section_data(section.id)
        with self.assertRaises(AccessError):
            self.dashboard.with_user(self.sales_only).read(['name'])
        widget = self.env['xammer.dashboard.widget'].search([('dashboard_id', '=', self.dashboard.id)])[:1]
        with self.assertRaises(AccessError):
            widget.with_user(self.sales_only).read(['name'])

    # ------------------------------------------------------------------ shipped dashboard
    def test_shipped_dashboard_renders_for_marketing_user(self):
        Section = self.env['xammer.dashboard.section'].with_user(self.marketer)
        widgets = []
        for section in self.dashboard.section_ids:
            data = Section.get_section_data(section.id, MARCH_ISO)
            widgets += data['widgets']
        self.assertEqual(len(widgets), EXPECTED_WIDGETS)
        for widget in widgets:
            with self.subTest(widget=widget['name']):
                self.assertFalse(widget['error'], widget['error'])
                self.assertFalse(widget['data'].get('is_sample'), "Real data is never labelled as sample")
        by_name = {w['name']: w['data'] for w in widgets}
        self.assertEqual(by_name['New Marketing Leads']['value'], 4)
        self.assertNotIn('Page views', by_name, "Website section is Coming soon for regular users")
        website = self.env.ref('xammer_dashboard_marketing.marketing_section_website')
        preview = self.env['xammer.dashboard.section'].with_user(self.admin_user).get_section_data(website.id, MARCH_ISO)
        self.assertTrue(preview['coming_soon'])
        self.assertEqual(len(preview['widgets']), WEBSITE_WIDGETS, "administrators get the preview")
        self.assertEqual({w['name']: w['data'] for w in preview['widgets']}['Page views']['value'], 3)

    # ------------------------------------------------------------------ configuration
    def test_config_validation(self):
        Widget = self.env['xammer.dashboard.widget']
        section = self.dashboard.section_ids[0]
        base = {'name': 'X', 'section_id': section.id, 'provider': 'marketing'}
        for widget_type, config in [
            ('kpi', {}),
            ('kpi', {'metric': 'nope'}),
            ('kpi', {'metric': 'leads_over_time'}),
            ('chart', {'metric': 'leads_new'}),
            ('table', {'metric': 'recent_leads', 'limit': 0}),
            ('table', {'metric': 'recent_leads', 'limit': 51}),
            ('table', {'metric': 'recent_leads', 'limit': '5'}),
            ('kpi', {'metric': 'leads_new', 'limit': 5}),
            ('kpi', {'metric': 'leads_new', 'domain': "[('id', '>', 0)]"}),
            ('kpi', {'metric': 'leads_new; DROP TABLE crm_lead'}),
        ]:
            with self.subTest(widget_type=widget_type, config=config):
                with self.assertRaises(ValidationError):
                    Widget.create({**base, 'widget_type': widget_type, 'config': json.dumps(config)})
        Widget.create({**base, 'widget_type': 'table', 'config': json.dumps({'metric': 'recent_leads', 'limit': 5})})

    def test_provider_registered(self):
        self.assertIn(('marketing', 'Marketing (CRM and website)'),
                      self.env['xammer.dashboard.widget']._selection_provider())
        providers = self.env['xammer.dashboard.provider']._get_providers()
        self.assertIn('marketing', providers)
        # The static fixtures provider only exists where the development switch is on.
        dev = self.env['ir.config_parameter'].sudo().get_param('xammer_dashboard.development_data') == 'True'
        self.assertEqual('sample' in providers, dev)


MARCH_ISO = {'date_from': '2025-03-01', 'date_to': '2025-03-31'}
