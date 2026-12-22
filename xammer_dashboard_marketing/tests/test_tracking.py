# -*- coding: utf-8 -*-
import json
from datetime import date, timedelta

from odoo import Command, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, tagged
from odoo.tests.common import TransactionCase

MARCH = (date(2025, 3, 1), date(2025, 3, 31))
MARCH_ISO = {'date_from': '2025-03-01', 'date_to': '2025-03-31'}
CHATBOT_XMLID = 'xammer_livechat_ai.utm_medium_website_chatbot'
MARKETING_MARCH = ['Web enquiry', 'Web quote', 'Chat lead one', 'Chat lead two', 'Event booth (lost)',
                   'Chatbot enquiry from the form']
NOT_MARKETING_MARCH = ['Sales call', 'Desk entry', 'Phone call', 'Walk-in']


def ensure_chatbot_medium(env):
    """The chatbot addon owns this medium (flagged Marketing on install). Where it is not installed,
    create it the same way."""
    data = env['ir.model.data']
    medium_id = data._xmlid_to_res_id(CHATBOT_XMLID, raise_if_not_found=False)
    if not medium_id:
        medium = env['utm.medium'].create({'name': 'Website Chatbot'})
        module, name = CHATBOT_XMLID.split('.')
        data.create({'module': module, 'name': name, 'model': 'utm.medium', 'res_id': medium.id})
        medium_id = medium.id
    medium = env['utm.medium'].browse(medium_id)
    medium.sudo().xammer_marketing = True
    return medium


@tagged('post_install', '-at_install')
class TestLeadTracking(TransactionCase):
    """March 2025 (a period with no other data): 6 Marketing leads and 4 leads that are not Marketing."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def make_user(login, *xmlids):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login.replace('_', ' ').title(), 'login': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.set([cls.env.ref(x).id for x in xmlids])],
            })

        marketing = 'xammer_dashboard_marketing.group_marketing_dashboard'
        cls.marketer = make_user('tr_all', marketing, 'sales_team.group_sale_salesman_all_leads')
        cls.marketer_own = make_user('tr_own', marketing, 'sales_team.group_sale_salesman')
        cls.marketer_norights = make_user('tr_none', marketing)
        cls.sales_only = make_user('tr_sales', 'xammer_dashboard.group_dashboard_user',
                                   'sales_team.group_sale_salesman_all_leads')
        cls.admin_user = make_user('tr_admin', 'xammer_dashboard.group_dashboard_admin',
                                   'sales_team.group_sale_manager')

        ref = cls.env.ref
        cls.website = ref('utm.utm_medium_website')
        cls.chatbot = ensure_chatbot_medium(cls.env)
        cls.mk_manual = ref('xammer_dashboard_marketing.utm_medium_marketing_manual_entry')
        cls.manual = ref('xammer_dashboard_marketing.utm_medium_manual_entry')
        cls.sales_manual = ref('xammer_dashboard_marketing.utm_medium_sales_manual_entry')
        cls.phone_medium = ref('utm.utm_medium_phone')
        stages = cls.env['crm.stage'].search([], order='sequence, id')
        cls.stage_new, cls.stage_qualified, cls.stage_proposition = stages[0], stages[1], stages[2]

        Lead = cls.env['crm.lead'].with_context(active_test=False)

        def lead(name, created, medium=False, stage=None, user=False, **vals):
            record = Lead.create({
                'name': name, 'type': 'opportunity', 'medium_id': medium.id if medium else False,
                'stage_id': (stage or cls.stage_new).id, 'user_id': user.id if user else False, **vals})
            cls.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE id = %s", (created, record.id))
            return record

        # Marketing leads
        cls.l_web_new = lead('Web enquiry', '2025-03-03 10:00:00', cls.website,
                             email_from='anna@acme.test', phone='+1 555 0101')
        cls.l_web_qualified = lead('Web quote', '2025-03-10 10:00:00', cls.website, cls.stage_qualified,
                                   cls.marketer_own, email_from='bob@beta.test')
        cls.l_bot_proposition = lead('Chat lead one', '2025-03-12 10:00:00', cls.chatbot, cls.stage_proposition,
                                     cls.marketer, email_from='cara@gamma.test', phone='+1 555 0103')
        cls.l_bot_won = lead('Chat lead two', '2025-03-20 10:00:00', cls.chatbot, user=cls.marketer)
        cls.l_bot_won.action_set_won()
        cls.l_mk_lost = lead('Event booth (lost)', '2025-03-22 10:00:00', cls.mk_manual)
        cls.l_mk_lost.action_set_lost()
        # Name and description say "chatbot" but the medium says website: the medium wins.
        cls.l_decoy = lead('Chatbot enquiry from the form', '2025-03-28 10:00:00', cls.website,
                           cls.stage_new, cls.marketer_own, description='<p>Sent by the chatbot</p>')
        # Not Marketing, all unassigned and in March: they must never appear.
        cls.l_sales = lead('Sales call', '2025-03-05 10:00:00', cls.sales_manual, email_from='sales@acme.test')
        cls.l_manual = lead('Desk entry', '2025-03-06 10:00:00', cls.manual, cls.stage_qualified)
        cls.l_phone = lead('Phone call', '2025-03-07 10:00:00', cls.phone_medium)
        cls.l_untracked = lead('Walk-in', '2025-03-08 10:00:00')
        # Outside March
        cls.l_april = lead('April lead', '2025-04-02 10:00:00', cls.website)
        cls.l_feb = lead('February lead', '2025-02-10 10:00:00', cls.website)
        cls.env.invalidate_all()

        cls.l_web_qualified.with_user(cls.admin_user).activity_schedule(
            'mail.mail_activity_data_todo', date_deadline=date(2025, 3, 5), summary='Call back',
            user_id=cls.marketer.id)
        cls.env.invalidate_all()

    # ------------------------------------------------------------------ helpers
    def _payload(self, user, widget_type, metric, params=None, period=MARCH):
        widget = self.env['xammer.dashboard.widget'].sudo().new({
            'name': metric, 'widget_type': widget_type, 'provider': 'marketing',
            'config': json.dumps({'metric': metric})})
        return widget.with_user(user)._get_payload(
            {'date_from': period[0], 'date_to': period[1], 'params': params or {}})

    def _data(self, user, widget_type, metric, params=None, period=MARCH):
        payload = self._payload(user, widget_type, metric, params, period)
        self.assertFalse(payload['error'], payload['error'])
        return payload['data']

    def _kpi(self, metric, params=None, user=None):
        return self._data(user or self.marketer, 'kpi', metric, params)['value']

    def _table(self, params=None, user=None):
        return self._data(user or self.marketer, 'table', 'tracking_leads', params)

    def _names(self, params=None, user=None):
        return [row['lead'] for row in self._table(params, user)['rows']]

    def _records(self, link):
        """What a KPI card or chart bar opens, as the given user would see it."""
        return self.env[link['model']].with_context(active_test=False).search(link['domain'])

    # ------------------------------------------------------------------ Marketing classification
    def test_only_marketing_leads_are_tracked(self):
        names = self._names()
        self.assertCountEqual(names, MARKETING_MARCH)
        for name in NOT_MARKETING_MARCH:
            self.assertNotIn(name, names)

    def test_unassigned_marketing_leads_appear_unassigned_others_do_not(self):
        names = self._names({'unassigned': True})
        self.assertCountEqual(names, ['Web enquiry', 'Event booth (lost)'])
        self.assertEqual(self._kpi('tracking_unassigned'), 2)

    def test_lead_source_is_the_utm_medium(self):
        rows = {row['lead']: row for row in self._table()['rows']}
        source = lambda name: rows[name]['source']['text']  # noqa: E731
        self.assertEqual(source('Web enquiry'), 'Website')
        self.assertEqual(source('Chat lead one'), 'Website Chatbot')
        self.assertEqual(source('Event booth (lost)'), 'Marketing Manual Entry')
        self.assertEqual(source('Chatbot enquiry from the form'), 'Website',
                         "Never guessed from the lead's name or description")

    def test_classification_is_configurable(self):
        self.website.sudo().xammer_marketing = False
        self.assertCountEqual(self._names(), ['Chat lead one', 'Chat lead two', 'Event booth (lost)'])
        self.assertEqual(self._kpi('tracking_website'), 0, "an unflagged medium stops counting")
        self.phone_medium.sudo().xammer_marketing = True
        self.assertIn('Phone call', self._names())

    def test_no_marketing_source_means_no_marketing_lead(self):
        self.env['utm.medium'].sudo().search([('xammer_marketing', '=', True)]).xammer_marketing = False
        self.assertEqual(self._kpi('tracking_total'), 0)
        self.assertEqual(self._names(), [])

    def test_marketing_flag_is_for_dashboard_administrators(self):
        with self.assertRaises(AccessError):
            self.website.with_user(self.marketer).read(['xammer_marketing'])
        with self.assertRaises(AccessError):
            self.phone_medium.with_user(self.sales_only).write({'xammer_marketing': True})
        self.phone_medium.with_user(self.admin_user).write({'xammer_marketing': True})
        self.assertTrue(self.phone_medium.sudo().xammer_marketing)

    # ------------------------------------------------------------------ KPI cards
    def test_kpis_match_records(self):
        Lead = self.env['crm.lead'].with_context(active_test=False)
        march = [('create_date', '>=', '2025-03-01'), ('create_date', '<', '2025-04-01')]
        marketing = march + [('medium_id.name', 'in', ['Website', 'Website Chatbot', 'Marketing Manual Entry'])]
        self.assertEqual(self._kpi('tracking_total'), Lead.search_count(marketing))
        self.assertEqual(self._kpi('tracking_total'), 6)
        self.assertEqual(self._kpi('tracking_website'), 3)
        self.assertEqual(self._kpi('tracking_chatbot'), 2)
        self.assertEqual(self._kpi('tracking_in_progress'), 2, "Open Marketing leads past the first stage")
        self.assertEqual(self._kpi('tracking_converted'), Lead.search_count(marketing + [('won_status', '=', 'won')]))
        self.assertEqual(self._kpi('tracking_converted'), 1)

    def test_kpi_cards_open_their_leads(self):
        for metric in ('tracking_total', 'tracking_website', 'tracking_chatbot', 'tracking_unassigned',
                       'tracking_in_progress', 'tracking_converted'):
            with self.subTest(metric=metric):
                data = self._data(self.marketer, 'kpi', metric)
                self.assertEqual(len(self._records(data['records'])), data['value'])
                json.dumps(data['records'])  # sent to the browser as is

    def test_kpi_trend_only_with_a_baseline(self):
        total = self._data(self.marketer, 'kpi', 'tracking_total')
        self.assertEqual(total['trend'], 500.0, "6 now against the 1 Marketing lead of the previous 31 days")
        self.assertIn('vs previous 31 days', total['comparison'])
        self.assertNotIn('trend', self._data(self.marketer, 'kpi', 'tracking_unassigned'))
        self.assertNotIn('trend', self._data(self.marketer, 'kpi', 'tracking_chatbot'), "No baseline: no invented change")

    def test_date_range(self):
        early = (date(2025, 3, 1), date(2025, 3, 11))
        self.assertEqual(self._data(self.marketer, 'kpi', 'tracking_total', period=early)['value'], 2)
        names = [r['lead'] for r in self._data(self.marketer, 'table', 'tracking_leads', period=early)['rows']]
        self.assertCountEqual(names, ['Web enquiry', 'Web quote'])
        empty = (date(2024, 1, 1), date(2024, 1, 31))
        self.assertEqual(self._data(self.marketer, 'kpi', 'tracking_total', period=empty)['value'], 0)
        self.assertEqual(self._data(self.marketer, 'table', 'tracking_leads', period=empty)['rows'], [])

    # ------------------------------------------------------------------ table content
    def test_stage_owner_and_contact_come_from_crm(self):
        rows = {row['lead']: row for row in self._table()['rows']}
        self.assertEqual(rows['Web quote']['status']['text'], self.stage_qualified.name)
        self.assertEqual(rows['Chat lead one']['status']['text'], self.stage_proposition.name)
        self.assertEqual(rows['Chat lead two']['status']['tone'], 'success')
        self.assertEqual(rows['Event booth (lost)']['status']['tone'], 'danger')
        self.assertEqual(rows['Web enquiry']['status']['tone'], 'info')
        self.assertEqual(rows['Web quote']['assigned']['text'], self.marketer_own.name)
        self.assertEqual(rows['Chat lead one']['assigned']['text'], self.marketer.name)
        self.assertEqual(rows['Web enquiry']['assigned'], {'text': 'Unassigned', 'tone': 'muted'})
        self.assertEqual(rows['Web enquiry']['email'], 'anna@acme.test')
        self.assertEqual(rows['Web enquiry']['phone'], '+1 555 0101')
        self.assertEqual(rows['Event booth (lost)']['email'], '-')
        columns = self._table()['columns']
        self.assertEqual([c['key'] for c in columns], ['lead', 'email', 'phone', 'source', 'created', 'status',
                                                       'assigned', 'next_activity', 'actions'])
        self.assertEqual([c['label'] for c in columns][5], 'CRM Status')

    def test_next_activity(self):
        rows = {row['lead']: row for row in self._table()['rows']}
        scheduled = rows['Web quote']['next_activity']
        self.assertEqual(scheduled['text'], 'Call back')
        self.assertEqual(scheduled['tone'], 'danger', "Deadline in the past: overdue")
        self.assertTrue(scheduled['sub'])
        self.assertEqual(rows['Web enquiry']['next_activity'], {'text': 'No follow-up', 'tone': 'muted'})

    def test_newest_first_and_record_links(self):
        rows = self._table()['rows']
        self.assertEqual(rows[0]['lead'], 'Chatbot enquiry from the form')
        for row in rows:
            lead = self.env['crm.lead'].with_context(active_test=False).browse(row['_record']['id'])
            self.assertEqual(lead.name, row['lead'], "The action opens the lead the row describes")
            self.assertEqual(row['_record']['model'], 'crm.lead')
            self.assertEqual(row['_record']['user_id'], lead.user_id.id)

    # ------------------------------------------------------------------ filters
    def test_source_filter(self):
        self.assertCountEqual(self._names({'source': self.website.id}),
                              ['Web enquiry', 'Web quote', 'Chatbot enquiry from the form'])
        self.assertCountEqual(self._names({'source': self.chatbot.id}), ['Chat lead one', 'Chat lead two'])
        self.assertCountEqual(self._names({'source': self.mk_manual.id}), ['Event booth (lost)'])

    def test_a_non_marketing_source_cannot_be_selected(self):
        for medium in (self.sales_manual, self.manual, self.phone_medium):
            with self.subTest(medium=medium.name):
                payload = self._payload(self.marketer, 'table', 'tracking_leads', {'source': medium.id})
                self.assertIsNone(payload['data'])
                self.assertTrue(payload['error'])

    def test_stage_assignee_unassigned_and_search_filters(self):
        self.assertCountEqual(self._names({'stage_id': self.stage_qualified.id}), ['Web quote'],
                              "the non-Marketing lead in that stage is left out")
        self.assertCountEqual(self._names({'user_id': self.marketer_own.id}),
                              ['Web quote', 'Chatbot enquiry from the form'])
        self.assertCountEqual(self._names({'unassigned': True, 'user_id': self.marketer.id}),
                              ['Web enquiry', 'Event booth (lost)'], "Unassigned wins over a person")
        self.assertCountEqual(self._names({'q': 'ACME'}), ['Web enquiry'], "sales@acme.test is not Marketing")
        self.assertCountEqual(self._names({'q': 'gamma.test'}), ['Chat lead one'])
        self.assertCountEqual(self._names({'q': '0103'}), ['Chat lead one'])
        self.assertCountEqual(self._names({'q': 'chat lead'}), ['Chat lead one', 'Chat lead two'])
        self.assertEqual(self._names({'q': 'Sales call'}), [])
        self.assertEqual(self._names({'q': 'Walk-in'}), [])

    def test_filters_apply_to_every_widget_consistently(self):
        """Cards, charts and the table describe the same Marketing leads."""
        for params in ({}, {'source': self.website.id}, {'user_id': self.marketer_own.id},
                       {'unassigned': True}, {'stage_id': self.stage_new.id}, {'q': 'lead'},
                       {'source': self.chatbot.id, 'user_id': self.marketer.id}):
            with self.subTest(params=params):
                total = self._kpi('tracking_total', params)
                self.assertEqual(self._table(params)['pagination']['total'], total)
                for metric in ('tracking_by_source', 'tracking_by_stage', 'tracking_by_assignee'):
                    chart = self._data(self.marketer, 'chart', metric, params)
                    self.assertEqual(sum(chart['datasets'][0]['data']) if chart['datasets'] else 0, total, metric)
                over_time = self._data(self.marketer, 'chart', 'tracking_over_time', params)
                self.assertEqual(sum(sum(d['data']) for d in over_time['datasets']), total)

    def test_source_kpis_respect_the_source_filter(self):
        self.assertEqual(self._kpi('tracking_website', {'source': self.chatbot.id}), 0)
        self.assertEqual(self._kpi('tracking_chatbot', {'source': self.chatbot.id}), 2)
        self.assertEqual(self._kpi('tracking_converted', {'source': self.website.id}), 0)
        self.assertEqual(self._kpi('tracking_converted', {'source': self.chatbot.id}), 1)

    # ------------------------------------------------------------------ charts
    def test_charts(self):
        by_source = self._data(self.marketer, 'chart', 'tracking_by_source')
        self.assertEqual(dict(zip(by_source['labels'], by_source['datasets'][0]['data'])),
                         {'Website': 3, 'Website Chatbot': 2, 'Marketing Manual Entry': 1},
                         "Only Marketing sources, no 'Not tracked' or 'Other'")
        by_stage = self._data(self.marketer, 'chart', 'tracking_by_stage')
        self.assertEqual(dict(zip(by_stage['labels'], by_stage['datasets'][0]['data'])),
                         {self.stage_new.name: 2, self.stage_qualified.name: 1, self.stage_proposition.name: 1,
                          self.l_bot_won.stage_id.name: 1, 'Lost': 1})
        self.assertEqual(by_stage['labels'][0], self.stage_new.name, "Pipeline order")
        self.assertEqual(by_stage['labels'][-1], 'Lost')
        by_user = self._data(self.marketer, 'chart', 'tracking_by_assignee')
        self.assertEqual(dict(zip(by_user['labels'], by_user['datasets'][0]['data'])),
                         {self.marketer.name: 2, self.marketer_own.name: 2, 'Unassigned': 2})
        over_time = self._data(self.marketer, 'chart', 'tracking_over_time')
        self.assertEqual(len(over_time['labels']), 31)
        series = {d['label']: sum(d['data']) for d in over_time['datasets']}
        self.assertEqual(series, {'Website': 3, 'Website Chatbot': 2, 'Marketing Manual Entry': 1},
                         "One series per Marketing source with leads; no empty series")

    def test_chart_bars_open_their_leads(self):
        for metric in ('tracking_by_source', 'tracking_by_stage', 'tracking_by_assignee'):
            with self.subTest(metric=metric):
                chart = self._data(self.marketer, 'chart', metric)
                counts = chart['datasets'][0]['data']
                self.assertEqual([len(self._records(link)) for link in chart['segments']], counts)

    def test_empty_period_charts_are_empty(self):
        empty = (date(2024, 1, 1), date(2024, 1, 31))
        for metric in ('tracking_by_source', 'tracking_by_stage', 'tracking_by_assignee', 'tracking_over_time'):
            with self.subTest(metric=metric):
                self.assertEqual(self._data(self.marketer, 'chart', metric, period=empty)['labels'], [])

    # ------------------------------------------------------------------ pagination
    def test_server_side_pagination(self):
        Lead = self.env['crm.lead']
        for index in range(25):
            lead = Lead.create({'name': 'Bulk %02d' % index, 'type': 'opportunity', 'medium_id': self.website.id})
            self.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE id = %s",
                                ('2025-05-%02d 10:00:00' % (index + 1 if index < 28 else 28), lead.id))
        self.env.invalidate_all()
        may = (date(2025, 5, 1), date(2025, 5, 31))
        first = self._data(self.marketer, 'table', 'tracking_leads', {'page': 1}, may)
        second = self._data(self.marketer, 'table', 'tracking_leads', {'page': 2}, may)
        self.assertEqual(first['pagination'], {'total': 25, 'page': 1, 'page_size': 20})
        self.assertEqual((len(first['rows']), len(second['rows'])), (20, 5))
        self.assertFalse({r['lead'] for r in first['rows']} & {r['lead'] for r in second['rows']})
        beyond = self._data(self.marketer, 'table', 'tracking_leads', {'page': 99}, may)
        self.assertEqual(beyond['pagination']['page'], 2, "A page past the end shows the last page")

    # ------------------------------------------------------------------ security
    def test_record_rules_apply(self):
        """Own-documents rights: the user's own Marketing leads (and unassigned ones, as the CRM rule
        allows), never the non-Marketing leads that the same rule lets them read in CRM."""
        own = self._table(user=self.marketer_own)
        names = [row['lead'] for row in own['rows']]
        self.assertNotIn('Chat lead one', names)
        for name in NOT_MARKETING_MARCH:
            self.assertNotIn(name, names)
        self.assertTrue({'Web quote', 'Chatbot enquiry from the form'} <= set(names))
        self.assertEqual(self._kpi('tracking_total', user=self.marketer_own), own['pagination']['total'])
        self.assertLess(own['pagination']['total'], self._table()['pagination']['total'])

    def test_no_crm_rights_means_no_data(self):
        for widget_type, metric in (('kpi', 'tracking_total'), ('table', 'tracking_leads'),
                                    ('chart', 'tracking_by_source')):
            with self.subTest(metric=metric):
                payload = self._payload(self.marketer_norights, widget_type, metric)
                self.assertIsNone(payload['data'])
                self.assertEqual(payload['error_code'], 'access')

    def test_non_marketing_user_gets_nothing_even_with_crm_rights(self):
        for widget_type, metric in (('kpi', 'tracking_total'), ('table', 'tracking_leads')):
            payload = self._payload(self.sales_only, widget_type, metric)
            self.assertIsNone(payload['data'])
            self.assertEqual(payload['error_code'], 'access')

    def test_rpc_never_returns_excluded_leads(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        Section = self.env['xammer.dashboard.section']
        with self.assertRaises(AccessError):
            Section.with_user(self.sales_only).get_section_data(section.id, MARCH_ISO)
        denied = Section.with_user(self.marketer_norights).get_section_data(section.id, MARCH_ISO)
        self.assertTrue(all(w['data'] is None and w['error_code'] == 'access' for w in denied['widgets']))
        data = Section.with_user(self.marketer).get_section_data(section.id, MARCH_ISO)
        dump = json.dumps(data)
        for name in NOT_MARKETING_MARCH:
            self.assertNotIn(name, dump, "an excluded lead leaked through the dashboard RPC")
        self.assertNotIn('sales@acme.test', dump)
        names = {w['name']: w for w in data['widgets']}
        self.assertEqual(names['Marketing Leads']['data']['value'], 6)
        self.assertEqual(names['Lead Tracking']['data']['pagination']['total'], 6)
        self.assertEqual(len(data['widgets']), 11)

    def test_invalid_filters_are_rejected(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        Section = self.env['xammer.dashboard.section'].with_user(self.marketer)
        for params in ({'source': 'website'}, {'source': 999999}, {'source': self.sales_manual.id},
                       {'stage_id': 'x'}, {'user_id': True}, {'user_id': -1}, {'unassigned': False},
                       {'page': 0}, {'page': 10 ** 9}, {'q': 'x' * 101}, {'domain': "[('id', '>', 0)]"}):
            with self.subTest(params=params):
                data = Section.get_section_data(section.id, dict(MARCH_ISO, params=params))
                tracked = [w for w in data['widgets'] if w['name'] in ('Marketing Leads', 'Lead Tracking')]
                self.assertTrue(all(w['data'] is None and w['error'] for w in tracked), params)
        for bad in ({'k' * 41: 1}, {'q': ['a']}, {'q': {'a': 1}}, {'q': 'x' * 201}):
            with self.subTest(core_rejects=bad), self.assertRaises(UserError):
                Section.get_section_data(section.id, dict(MARCH_ISO, params=bad))

    def test_search_text_is_data_not_code(self):
        for text in ("' OR 1=1 --", "'); DROP TABLE crm_lead; --", "[('id','>',0)]"):
            with self.subTest(text=text):
                self.assertEqual(self._names({'q': text}), [])
        self.assertTrue(self.env['crm.lead'].search_count([]))

    # ------------------------------------------------------------------ actions and filter options
    def test_row_actions_follow_crm_permissions(self):
        for user in (self.marketer, self.marketer_own):
            for row in self._table(user=user)['rows']:
                lead = self.env['crm.lead'].with_context(active_test=False).browse(row['_record']['id']).with_user(user)
                self.assertIn('open', row['_actions'])
                self.assertIn('activities', row['_actions'])
                self.assertEqual('assign' in row['_actions'], lead.has_access('write'))
        other_users_lead = self.l_bot_proposition.with_user(self.marketer_own)
        with self.assertRaises(AccessError):
            other_users_lead.write({'user_id': self.marketer_own.id})
        mine = self.l_web_qualified.with_user(self.marketer_own)
        mine.write({'user_id': self.marketer.id})
        self.env.invalidate_all()
        self.assertEqual(self.l_web_qualified.user_id, self.marketer)

    def test_filter_definitions(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        Section = self.env['xammer.dashboard.section']
        definitions = {d['name']: d for d in Section.with_user(self.marketer).get_section_data(
            section.id, MARCH_ISO)['filters']}
        self.assertEqual(set(definitions), {'q', 'source', 'stage_id', 'user_id', 'unassigned'})
        sources = {o['label'] for o in definitions['source']['options']}
        self.assertTrue({'Website', 'Website Chatbot', 'Marketing Manual Entry', 'Marketing Campaign',
                         'Marketing Referral'} <= sources)
        self.assertFalse(sources & {'Manual Entry', 'Sales Manual Entry', 'Phone'})
        stages = self.env['crm.stage'].search([], order='sequence, id')
        self.assertEqual([o['label'] for o in definitions['stage_id']['options']], stages.mapped('name'))
        owners = {o['label'] for o in definitions['user_id']['options']}
        self.assertTrue({self.marketer.name, self.marketer_own.name} <= owners)
        own = {d['name']: d for d in Section.with_user(self.marketer_own).get_section_data(
            section.id, MARCH_ISO)['filters']}
        self.assertNotIn(self.marketer.name, {o['label'] for o in own['user_id']['options']},
                         "Assignee options come only from Marketing leads the user can see")
        overview = self.env.ref('xammer_dashboard_marketing.marketing_section_overview')
        self.assertEqual(Section.with_user(self.marketer).get_section_data(overview.id, MARCH_ISO)['filters'], [])

    def test_config_validation(self):
        Widget = self.env['xammer.dashboard.widget']
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        base = {'name': 'X', 'section_id': section.id, 'provider': 'marketing'}
        for widget_type, config in [('kpi', {'metric': 'tracking_by_source'}), ('chart', {'metric': 'tracking_total'}),
                                    ('table', {'metric': 'tracking_leads', 'limit': 5})]:
            with self.subTest(config=config), self.assertRaises(ValidationError):
                Widget.create({**base, 'widget_type': widget_type, 'config': json.dumps(config)})
        Widget.create({**base, 'widget_type': 'table', 'config': json.dumps({'metric': 'tracking_leads'})})

    def test_shipped_tracking_section(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        self.assertEqual(section.dashboard_id.name, 'Marketing')
        by_type = {}
        for widget in section.widget_ids:
            by_type.setdefault(widget.widget_type, []).append(widget.name)
        self.assertEqual(by_type['kpi'], ['Marketing Leads', 'Website Leads', 'Website Chatbot Leads',
                                          'Unassigned Leads', 'Leads In Progress', 'Converted Leads'])
        self.assertEqual(len(by_type['chart']), 4)
        self.assertEqual(by_type['table'], ['Lead Tracking'])


@tagged('post_install', '-at_install')
class TestMarketingConsistency(TransactionCase):
    """Overview, Lead Pipeline and Lead Tracking count the same Marketing leads, and the sections
    come in the agreed order with Website marked Coming soon."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Consistency admin', 'login': 'cons_admin',
            'group_ids': [Command.set([cls.env.ref('xammer_dashboard.group_dashboard_admin').id,
                                       cls.env.ref('sales_team.group_sale_manager').id])]})
        cls.marketer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Consistency marketer', 'login': 'cons_marketer',
            'group_ids': [Command.set([cls.env.ref('xammer_dashboard_marketing.group_marketing_dashboard').id,
                                       cls.env.ref('sales_team.group_sale_salesman_all_leads').id])]})
        website = cls.env.ref('utm.utm_medium_website')
        stages = cls.env['crm.stage'].search([], order='sequence, id')
        Lead = cls.env['crm.lead']
        cls.leads = Lead.create([
            {'name': 'C1', 'type': 'opportunity', 'medium_id': website.id},
            {'name': 'C2', 'type': 'opportunity', 'medium_id': website.id, 'stage_id': stages[1].id},
            {'name': 'C3', 'type': 'opportunity', 'medium_id': website.id},
            {'name': 'C4 sales', 'type': 'opportunity',
             'medium_id': cls.env.ref('xammer_dashboard_marketing.utm_medium_sales_manual_entry').id},
            {'name': 'C5 none', 'type': 'opportunity', 'stage_id': stages[1].id},
        ])
        cls.leads[2].action_set_won()
        for lead in cls.leads:
            cls.env.cr.execute("UPDATE crm_lead SET create_date = '2025-06-10 10:00:00' WHERE id = %s", (lead.id,))
        cls.env.invalidate_all()

    def _widgets(self, xmlid):
        section = self.env.ref('xammer_dashboard_marketing.%s' % xmlid)
        data = self.env['xammer.dashboard.section'].with_user(self.marketer).get_section_data(
            section.id, {'date_from': '2025-06-01', 'date_to': '2025-06-30'})
        return {w['name']: w['data'] for w in data['widgets']}

    def test_pages_agree(self):
        overview = self._widgets('marketing_section_overview')
        tracking = self._widgets('marketing_section_tracking')
        pipeline = self._widgets('marketing_section_pipeline')
        new = overview['New Marketing Leads']['value']
        self.assertEqual(new, 3)
        self.assertEqual(tracking['Marketing Leads']['value'], new)
        self.assertEqual(tracking['Lead Tracking']['pagination']['total'], new)
        self.assertEqual(sum(overview['Marketing Leads by Source']['datasets'][0]['data']), new)
        self.assertEqual(sum(pipeline['Marketing Lead Status']['datasets'][0]['data']), new)
        self.assertEqual(len(pipeline['Recent Marketing Leads']['rows']), new)
        self.assertEqual(sum(overview['Marketing Leads Over Time']['datasets'][0]['data']), new)
        self.assertEqual(overview['Converted Leads']['value'], tracking['Converted Leads']['value'])
        self.assertEqual(overview['Converted Leads']['value'], 1)
        # Qualified: past the first stage (C2 open in stage 2, C3 won), not the non-Marketing C5.
        self.assertEqual(overview['Qualified Leads']['value'], 2)
        self.assertEqual(pipeline['Conversion rate']['value'], round(1 / 3 * 100, 1))
        status = dict(zip(pipeline['Marketing Lead Status']['labels'],
                          pipeline['Marketing Lead Status']['datasets'][0]['data']))
        tracking_status = dict(zip(tracking['Leads by Status']['labels'], tracking['Leads by Status']['datasets'][0]['data']))
        self.assertEqual(status, tracking_status, "Lead Pipeline and Lead Tracking show the same status split")

    def test_section_order_and_coming_soon(self):
        navigation = self.env['xammer.dashboard'].with_user(self.marketer).get_navigation()
        marketing = next(d for d in navigation if d['name'] == 'Marketing')
        self.assertEqual([s['name'] for s in marketing['sections']],
                         ['Overview', 'Lead Tracking', 'Lead Pipeline', 'Website'])
        self.assertEqual([s['coming_soon'] for s in marketing['sections']], [False, False, False, True])

    def test_default_marketing_sources(self):
        """Set by install, whatever the install order of the chatbot addon. Not via test helpers."""
        flagged = lambda xmlid: self.env.ref(xmlid).sudo().xammer_marketing  # noqa: E731
        self.assertTrue(flagged('utm.utm_medium_website'))
        for xmlid in ('utm_medium_marketing_manual_entry', 'utm_medium_marketing_campaign',
                      'utm_medium_marketing_referral'):
            self.assertTrue(flagged('xammer_dashboard_marketing.' + xmlid), xmlid)
        for xmlid in ('xammer_dashboard_marketing.utm_medium_manual_entry',
                      'xammer_dashboard_marketing.utm_medium_sales_manual_entry', 'utm.utm_medium_phone',
                      'utm.utm_medium_email'):
            self.assertFalse(flagged(xmlid), xmlid)
        if self.env['ir.module.module'].search_count([('name', '=', 'xammer_livechat_ai'), ('state', '=', 'installed')]):
            self.assertTrue(flagged('xammer_livechat_ai.utm_medium_website_chatbot'))

    def test_website_section_is_held_back_but_kept(self):
        website = self.env.ref('xammer_dashboard_marketing.marketing_section_website')
        Section = self.env['xammer.dashboard.section']
        regular = Section.with_user(self.marketer).get_section_data(website.id)
        self.assertTrue(regular['coming_soon'])
        self.assertEqual(regular['widgets'], [], "no unverified figures for regular users")
        preview = Section.with_user(self.admin_user).get_section_data(website.id)
        self.assertEqual(sorted(w['name'] for w in preview['widgets']),
                         ['Page views', 'Website traffic', 'Website visitors'], "implementation preserved")
        self.assertTrue(all(not w['error'] for w in preview['widgets']))


@tagged('post_install', '-at_install')
class TestManualEntrySource(TransactionCase):
    """Leads created by hand get an explicit, non-Marketing origin; nothing else is changed."""

    def test_form_lead_defaults_to_manual_entry(self):
        lead = Form(self.env['crm.lead'])
        lead.name = 'Typed in the CRM form'
        record = lead.save()
        self.assertEqual(record.medium_id, self.env.ref('xammer_dashboard_marketing.utm_medium_manual_entry'))
        self.assertFalse(record.medium_id.sudo().xammer_marketing, "a manual entry is not Marketing")

    def test_marketing_user_can_mark_a_manual_lead_as_marketing(self):
        lead = Form(self.env['crm.lead'])
        lead.name = 'Marketing event contact'
        lead.medium_id = self.env.ref('xammer_dashboard_marketing.utm_medium_marketing_manual_entry')
        self.assertTrue(lead.save().medium_id.sudo().xammer_marketing)

    def test_existing_attribution_is_not_overwritten(self):
        phone = self.env.ref('utm.utm_medium_phone')
        lead = Form(self.env['crm.lead'].with_context(default_medium_id=phone.id))
        lead.name = 'Called in'
        self.assertEqual(lead.save().medium_id, phone)

    def test_programmatic_creation_is_not_classified(self):
        """Imports, email gateway, API: no medium is invented."""
        lead = self.env['crm.lead'].create({'name': 'Imported lead'})
        self.assertFalse(lead.medium_id)


@tagged('post_install', '-at_install')
class TestWebsiteFormLeadSource(HttpCase):

    def test_website_form_lead_is_a_marketing_website_lead(self):
        """A real submission of the website contact form: medium Website, counted as Marketing."""
        self.authenticate(None, None)
        response = self.url_open('/website/form/crm.lead', data={
            'name': 'Form submission test', 'contact_name': 'Dana Form', 'email_from': 'dana@form.test',
            'phone': '+1 555 0199', 'csrf_token': http.Request.csrf_token(self)})
        self.assertEqual(response.status_code, 200)
        lead = self.env['crm.lead'].sudo().search([('email_from', '=', 'dana@form.test')])
        self.assertEqual(len(lead), 1)
        self.assertEqual(lead.medium_id, self.env.ref('utm.utm_medium_website'))
        marketer = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Form marketer', 'login': 'form_marketer', 'email': 'fm@example.test',
            'group_ids': [Command.set([
                self.env.ref('xammer_dashboard_marketing.group_marketing_dashboard').id,
                self.env.ref('sales_team.group_sale_salesman_all_leads').id])],
        })
        today = date.today()
        around = {'date_from': today - timedelta(days=1), 'date_to': today + timedelta(days=1)}
        widget = self.env['xammer.dashboard.widget'].sudo().new({
            'name': 'Leads', 'widget_type': 'table', 'provider': 'marketing',
            'config': json.dumps({'metric': 'tracking_leads'})})
        payload = widget.with_user(marketer)._get_payload(
            dict(around, params={'q': 'dana@form.test'}))
        self.assertFalse(payload['error'], payload['error'])
        rows = payload['data']['rows']
        self.assertEqual([row['source']['text'] for row in rows], ['Website'])
