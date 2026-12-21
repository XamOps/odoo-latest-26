# -*- coding: utf-8 -*-
import json
from datetime import date

from odoo import Command, http
from datetime import timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import TransactionCase

MARCH = (date(2025, 3, 1), date(2025, 3, 31))
MARCH_ISO = {'date_from': '2025-03-01', 'date_to': '2025-03-31'}
CHATBOT_XMLID = 'xammer_livechat_ai.utm_medium_website_chatbot'


def ensure_chatbot_medium(env):
    """The chatbot addon owns this medium. Where it is not installed, create it the same way."""
    data = env['ir.model.data']
    medium_id = data._xmlid_to_res_id(CHATBOT_XMLID, raise_if_not_found=False)
    if not medium_id:
        medium = env['utm.medium'].create({'name': 'Website Chatbot'})
        module, name = CHATBOT_XMLID.split('.')
        data.create({'module': module, 'name': name, 'model': 'utm.medium', 'res_id': medium.id})
        medium_id = medium.id
    return env['utm.medium'].browse(medium_id)


@tagged('post_install', '-at_install')
class TestLeadTracking(TransactionCase):
    """Leads of March 2025 (a period with no other data) with known source, stage and owner."""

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

        cls.website = cls.env.ref('utm.utm_medium_website')
        cls.chatbot = ensure_chatbot_medium(cls.env)
        cls.phone_medium = cls.env.ref('utm.utm_medium_phone')
        stages = cls.env['crm.stage'].search([], order='sequence, id')
        cls.stage_new, cls.stage_qualified, cls.stage_proposition = stages[0], stages[1], stages[2]

        Lead = cls.env['crm.lead'].with_context(active_test=False)

        def lead(name, created, medium=False, stage=None, user=False, **vals):
            record = Lead.create({
                'name': name, 'type': 'opportunity', 'medium_id': medium.id if medium else False,
                'stage_id': (stage or cls.stage_new).id, 'user_id': user.id if user else False, **vals})
            cls.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE id = %s", (created, record.id))
            return record

        cls.l_web_new = lead('Web enquiry', '2025-03-03 10:00:00', cls.website,
                             email_from='anna@acme.test', phone='+1 555 0101')
        cls.l_web_qualified = lead('Web quote', '2025-03-10 10:00:00', cls.website, cls.stage_qualified,
                                   cls.marketer_own, email_from='bob@beta.test')
        cls.l_bot_proposition = lead('Chat lead one', '2025-03-12 10:00:00', cls.chatbot, cls.stage_proposition,
                                     cls.marketer, email_from='cara@gamma.test', phone='+1 555 0103')
        cls.l_bot_won = lead('Chat lead two', '2025-03-20 10:00:00', cls.chatbot, user=cls.marketer)
        cls.l_bot_won.action_set_won()
        cls.l_other_lost = lead('Phone call', '2025-03-22 10:00:00', cls.phone_medium)
        cls.l_other_lost.action_set_lost()
        cls.l_no_medium = lead('Walk-in', '2025-03-25 10:00:00')
        # Name and description say "chatbot" but the medium says website: the medium wins.
        cls.l_decoy = lead('Chatbot enquiry from the form', '2025-03-28 10:00:00', cls.website,
                           cls.stage_new, cls.marketer_own, description='<p>Sent by the chatbot</p>')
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

    # ------------------------------------------------------------------ source identification
    def test_source_comes_from_the_utm_medium(self):
        rows = {row['lead']: row for row in self._table()['rows']}
        source = lambda name: rows[name]['source']['text']  # noqa: E731
        self.assertEqual(source('Web enquiry'), 'Website')
        self.assertEqual(source('Web quote'), 'Website')
        self.assertEqual(source('Chat lead one'), 'Website Chatbot')
        self.assertEqual(source('Chat lead two'), 'Website Chatbot')
        self.assertEqual(source('Phone call'), 'Other')
        self.assertEqual(rows['Phone call']['source']['sub'], 'Phone', "The actual UTM medium is shown")
        self.assertEqual(source('Walk-in'), 'Other')
        self.assertEqual(source('Chatbot enquiry from the form'), 'Website',
                         "Never guessed from the lead's name or description")

    def test_source_filter(self):
        self.assertCountEqual(self._names({'source': 'website'}),
                              ['Web enquiry', 'Web quote', 'Chatbot enquiry from the form'])
        self.assertCountEqual(self._names({'source': 'chatbot'}), ['Chat lead one', 'Chat lead two'])
        self.assertCountEqual(self._names({'source': 'other'}), ['Phone call', 'Walk-in'])

    def test_without_chatbot_medium_nothing_is_chatbot(self):
        self.env['ir.model.data'].search([('module', '=', 'xammer_livechat_ai'),
                                          ('name', '=', 'utm_medium_website_chatbot')]).write({'name': 'renamed'})
        self.env.registry.clear_cache()
        self.assertEqual(self._kpi('tracking_chatbot'), 0)
        self.assertEqual(self._kpi('tracking_total'), self._kpi('tracking_website') + 4,
                         "Former chatbot leads are 'Other', not guessed")

    # ------------------------------------------------------------------ KPI cards
    def test_kpis_match_records(self):
        Lead = self.env['crm.lead'].with_context(active_test=False)
        march = [('create_date', '>=', '2025-03-01'), ('create_date', '<', '2025-04-01')]
        self.assertEqual(self._kpi('tracking_total'), Lead.search_count(march))
        self.assertEqual(self._kpi('tracking_total'), 7)
        self.assertEqual(self._kpi('tracking_website'), 3)
        self.assertEqual(self._kpi('tracking_chatbot'), 2)
        self.assertEqual(self._kpi('tracking_unassigned'), Lead.search_count(march + [('user_id', '=', False)]))
        self.assertEqual(self._kpi('tracking_unassigned'), 3)
        self.assertEqual(self._kpi('tracking_in_progress'), 2, "Open leads past the first stage")
        self.assertEqual(self._kpi('tracking_converted'), Lead.search_count(march + [('won_status', '=', 'won')]))
        self.assertEqual(self._kpi('tracking_converted'), 1)

    def test_kpi_trend_only_with_a_baseline(self):
        total = self._data(self.marketer, 'kpi', 'tracking_total')
        self.assertEqual(total['trend'], 600.0, "7 now against the 1 lead of the previous 31 days")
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
        self.assertEqual(rows['Phone call']['status']['tone'], 'danger')
        self.assertEqual(rows['Web enquiry']['status']['tone'], 'info')
        self.assertEqual(rows['Web quote']['assigned']['text'], self.marketer_own.name)
        self.assertEqual(rows['Chat lead one']['assigned']['text'], self.marketer.name)
        self.assertEqual(rows['Web enquiry']['assigned'], {'text': 'Unassigned', 'tone': 'muted'})
        self.assertEqual(rows['Web enquiry']['email'], 'anna@acme.test')
        self.assertEqual(rows['Web enquiry']['phone'], '+1 555 0101')
        self.assertEqual(rows['Walk-in']['email'], '-')
        stages = {col['key']: col['type'] for col in self._table()['columns']}
        self.assertEqual(list(stages), ['lead', 'email', 'phone', 'source', 'created', 'status',
                                        'assigned', 'next_activity', 'actions'])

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
    def test_stage_assignee_unassigned_and_search_filters(self):
        self.assertCountEqual(self._names({'stage_id': self.stage_qualified.id}), ['Web quote'])
        self.assertCountEqual(self._names({'user_id': self.marketer_own.id}),
                              ['Web quote', 'Chatbot enquiry from the form'])
        self.assertCountEqual(self._names({'unassigned': True}), ['Web enquiry', 'Phone call', 'Walk-in'])
        self.assertCountEqual(self._names({'unassigned': True, 'user_id': self.marketer.id}),
                              ['Web enquiry', 'Phone call', 'Walk-in'], "Unassigned wins over a person")
        self.assertCountEqual(self._names({'q': 'ACME'}), ['Web enquiry'])
        self.assertCountEqual(self._names({'q': 'gamma.test'}), ['Chat lead one'])
        self.assertCountEqual(self._names({'q': '0103'}), ['Chat lead one'])
        self.assertCountEqual(self._names({'q': 'chat lead'}), ['Chat lead one', 'Chat lead two'])
        self.assertEqual(self._names({'q': 'no such lead'}), [])

    def test_filters_apply_to_every_widget_consistently(self):
        """Cards, charts and the table describe the same selection of leads."""
        for params in ({}, {'source': 'website'}, {'user_id': self.marketer_own.id},
                       {'unassigned': True}, {'stage_id': self.stage_new.id}, {'q': 'lead'},
                       {'source': 'chatbot', 'user_id': self.marketer.id}):
            with self.subTest(params=params):
                total = self._kpi('tracking_total', params)
                self.assertEqual(self._table(params)['pagination']['total'], total)
                for metric in ('tracking_by_source', 'tracking_by_stage', 'tracking_by_assignee'):
                    chart = self._data(self.marketer, 'chart', metric, params)
                    self.assertEqual(sum(chart['datasets'][0]['data']) if chart['datasets'] else 0, total, metric)
                over_time = self._data(self.marketer, 'chart', 'tracking_over_time', params)
                self.assertEqual(sum(sum(d['data']) for d in over_time['datasets']), total)

    def test_source_kpis_respect_the_source_filter(self):
        self.assertEqual(self._kpi('tracking_website', {'source': 'chatbot'}), 0)
        self.assertEqual(self._kpi('tracking_chatbot', {'source': 'chatbot'}), 2)
        self.assertEqual(self._kpi('tracking_converted', {'source': 'website'}), 0)
        self.assertEqual(self._kpi('tracking_converted', {'source': 'chatbot'}), 1)

    # ------------------------------------------------------------------ charts
    def test_charts(self):
        by_source = self._data(self.marketer, 'chart', 'tracking_by_source')
        self.assertEqual(dict(zip(by_source['labels'], by_source['datasets'][0]['data'])),
                         {'Website': 3, 'Website Chatbot': 2, 'Other': 2})
        by_stage = self._data(self.marketer, 'chart', 'tracking_by_stage')
        counts = dict(zip(by_stage['labels'], by_stage['datasets'][0]['data']))
        self.assertEqual(counts[self.stage_qualified.name], 1)
        self.assertEqual(counts[self.stage_proposition.name], 1)
        self.assertEqual(by_stage['labels'][0], self.stage_new.name, "Pipeline order")
        by_user = self._data(self.marketer, 'chart', 'tracking_by_assignee')
        counts = dict(zip(by_user['labels'], by_user['datasets'][0]['data']))
        self.assertEqual(counts[self.marketer.name], 2)
        self.assertEqual(counts[self.marketer_own.name], 2)
        self.assertEqual(counts['Unassigned'], 3)
        over_time = self._data(self.marketer, 'chart', 'tracking_over_time')
        self.assertEqual(len(over_time['labels']), 31)
        series = {d['label']: d['data'] for d in over_time['datasets']}
        self.assertEqual((sum(series['Website']), sum(series['Website Chatbot']), sum(series['Other'])), (3, 2, 2))
        self.assertEqual(series['Website'][2], 1, "3 March")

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
        """A salesperson with own-documents rights only sees the leads they own (or unassigned)."""
        own = self._table(user=self.marketer_own)
        self.assertCountEqual(
            [row['lead'] for row in own['rows']],
            ['Web enquiry', 'Web quote', 'Phone call', 'Walk-in', 'Chatbot enquiry from the form'],
            "Own leads and unassigned leads, as the standard CRM rule allows")
        self.assertNotIn('Chat lead one', [row['lead'] for row in own['rows']])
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

    def test_rpc_is_authorized_on_the_server(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        Section = self.env['xammer.dashboard.section']
        with self.assertRaises(AccessError):
            Section.with_user(self.sales_only).get_section_data(section.id, MARCH_ISO)
        # Marketing group without CRM rights: the dashboard opens, every widget refuses its data.
        denied = Section.with_user(self.marketer_norights).get_section_data(section.id, MARCH_ISO)
        self.assertTrue(all(w['data'] is None and w['error_code'] == 'access' for w in denied['widgets']))
        data = Section.with_user(self.marketer).get_section_data(section.id, MARCH_ISO)
        names = {w['name']: w for w in data['widgets']}
        self.assertEqual(names['Total Marketing Leads']['data']['value'], 7)
        self.assertEqual(names['Lead Tracking']['data']['pagination']['total'], 7)
        self.assertEqual(len(data['widgets']), 11)

    def test_invalid_filters_are_rejected(self):
        section = self.env.ref('xammer_dashboard_marketing.marketing_section_tracking')
        Section = self.env['xammer.dashboard.section'].with_user(self.marketer)
        for params in ({'source': 'bogus'}, {'stage_id': 'x'}, {'user_id': True}, {'user_id': -1},
                       {'unassigned': False}, {'page': 0}, {'page': 10 ** 9}, {'q': 'x' * 101},
                       {'domain': "[('id', '>', 0)]"}):
            with self.subTest(params=params):
                data = Section.get_section_data(section.id, dict(MARCH_ISO, params=params))
                tracked = [w for w in data['widgets'] if w['name'] in ('Total Marketing Leads', 'Lead Tracking')]
                self.assertTrue(all(w['data'] is None and w['error'] for w in tracked), params)
        for bad in ({'k' * 41: 1}, {'q': ['a']}, {'q': {'a': 1}}, {'q': 'x' * 201}):
            with self.subTest(core_rejects=bad), self.assertRaises(UserError):
                Section.get_section_data(section.id, dict(MARCH_ISO, params=bad))
        with self.assertRaises(UserError):
            Section.get_section_data(section.id, dict(MARCH_ISO, params='not a dict'))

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
        # The assignment itself is a standard ORM write: the CRM rules decide.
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
        self.assertEqual([o['value'] for o in definitions['source']['options']], ['website', 'chatbot', 'other'])
        stages = self.env['crm.stage'].search([], order='sequence, id')
        self.assertEqual([o['label'] for o in definitions['stage_id']['options']], stages.mapped('name'))
        owners = {o['label'] for o in definitions['user_id']['options']}
        self.assertTrue({self.marketer.name, self.marketer_own.name} <= owners)
        own = {d['name']: d for d in Section.with_user(self.marketer_own).get_section_data(
            section.id, MARCH_ISO)['filters']}
        self.assertNotIn(self.marketer.name, {o['label'] for o in own['user_id']['options']},
                         "Assignee options come only from leads the user can see")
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
        self.assertEqual(by_type['kpi'], ['Total Marketing Leads', 'Website Leads', 'Website Chatbot Leads',
                                          'Unassigned Leads', 'Leads In Progress', 'Converted Leads'])
        self.assertEqual(len(by_type['chart']), 4)
        self.assertEqual(by_type['table'], ['Lead Tracking'])


@tagged('post_install', '-at_install')
class TestWebsiteFormLeadSource(HttpCase):

    def test_website_form_lead_is_a_website_lead(self):
        """A real submission of the website contact form: medium Website, not chatbot, not guessed."""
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
