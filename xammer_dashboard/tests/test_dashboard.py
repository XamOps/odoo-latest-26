# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestXammerDashboard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The static provider is development-only and off by default; these tests need it.
        cls.env['ir.config_parameter'].sudo().set_param('xammer_dashboard.development_data', 'True')
        cls.group_a = cls.env['res.groups'].create({'name': 'XD test group A'})
        cls.group_b = cls.env['res.groups'].create({'name': 'XD test group B'})

        def make_user(login, *xmlids, groups=()):
            group_ids = [cls.env.ref(x).id for x in xmlids] + [g.id for g in groups]
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.set(group_ids)],
            })

        cls.admin_user = make_user('xd_admin', 'xammer_dashboard.group_dashboard_admin')
        cls.user_a = make_user('xd_user_a', 'xammer_dashboard.group_dashboard_user', groups=cls.group_a)
        cls.user_b = make_user('xd_user_b', 'xammer_dashboard.group_dashboard_user', groups=cls.group_b)
        cls.outsider = make_user('xd_outsider', 'base.group_user')

        Dashboard = cls.env['xammer.dashboard']
        cls.dashboard = Dashboard.create({'name': 'XD A only', 'group_ids': [Command.set(cls.group_a.ids)]})
        cls.dashboard_nogroup = Dashboard.create({'name': 'XD no group'})
        cls.section = cls.env['xammer.dashboard.section'].create({
            'name': 'S1', 'dashboard_id': cls.dashboard.id, 'sequence': 1})
        cls.section_off = cls.env['xammer.dashboard.section'].create({
            'name': 'S off', 'dashboard_id': cls.dashboard.id, 'sequence': 2, 'active': False})
        cls.section_nogroup = cls.env['xammer.dashboard.section'].create({
            'name': 'S hidden', 'dashboard_id': cls.dashboard_nogroup.id})
        Widget = cls.env['xammer.dashboard.widget']
        cls.kpi = Widget.create({
            'name': 'K', 'section_id': cls.section.id, 'widget_type': 'kpi', 'sequence': 20,
            'config': json.dumps({'value': 5, 'format': 'number'})})
        cls.kpi_first = Widget.create({
            'name': 'K0', 'section_id': cls.section.id, 'widget_type': 'kpi', 'sequence': 10,
            'config': json.dumps({'value': 1})})
        cls.chart = Widget.create({
            'name': 'C', 'section_id': cls.section.id, 'widget_type': 'chart', 'sequence': 30,
            'config': json.dumps({'chart_type': 'bar', 'labels': ['a', 'b'],
                                  'datasets': [{'label': 'x', 'data': [1, 2]}]})})
        cls.table = Widget.create({
            'name': 'T', 'section_id': cls.section.id, 'widget_type': 'table', 'sequence': 40,
            'config': json.dumps({'columns': [{'key': 'k', 'label': 'K'}], 'rows': [{'k': 'v'}]})})

    def _nav_ids(self, user):
        navigation = self.env['xammer.dashboard'].with_user(user).get_navigation()
        return {d['id'] for d in navigation}

    # ------------------------------------------------------------ configuration
    def test_admin_configures_dashboard(self):
        Dashboard = self.env['xammer.dashboard'].with_user(self.admin_user)
        dashboard = Dashboard.create({'name': 'New', 'group_ids': [Command.link(self.group_a.id)]})
        section = self.env['xammer.dashboard.section'].with_user(self.admin_user).create(
            {'name': 'Sec', 'dashboard_id': dashboard.id})
        widget = self.env['xammer.dashboard.widget'].with_user(self.admin_user).create(
            {'name': 'W', 'section_id': section.id, 'config': '{"value": 1}'})
        self.assertEqual(widget.dashboard_id, dashboard)
        self.assertEqual(dashboard.section_count, 1)
        dashboard.active = False
        self.assertNotIn(dashboard.id, self._nav_ids(self.admin_user))
        widget.unlink()
        self.assertFalse(widget.exists())

    def test_sections_and_widgets_are_ordered(self):
        other = self.env['xammer.dashboard.section'].create(
            {'name': 'S0', 'dashboard_id': self.dashboard.id, 'sequence': 0})
        nav = self.env['xammer.dashboard'].with_user(self.user_a).get_navigation()
        mine = next(d for d in nav if d['id'] == self.dashboard.id)
        self.assertEqual([s['id'] for s in mine['sections']], [other.id, self.section.id],
                         "Sections follow their sequence and archived ones are hidden")
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertEqual([w['name'] for w in data['widgets']], ['K0', 'K', 'C', 'T'])
        self.kpi_first.sequence = 99
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertEqual([w['name'] for w in data['widgets']], ['K', 'C', 'T', 'K0'])

    def test_archived_widget_is_not_served(self):
        self.kpi.active = False
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertNotIn('K', [w['name'] for w in data['widgets']])

    # ------------------------------------------------------------ widget configuration
    def test_config_validation(self):
        Widget = self.env['xammer.dashboard.widget']
        base = {'name': 'Bad', 'section_id': self.section.id}
        bad_configs = [
            ('kpi', 'not json'),
            ('kpi', '[1, 2]'),
            ('kpi', '{}'),
            ('kpi', '{"value": 1, "format": "bogus"}'),
            ('kpi', '{"value": 1, "icon": "x\\" onclick=\\"y"}'),
            ('kpi', '{"value": true}'),
            ('chart', '{"labels": ["a"], "datasets": [{"label": "x", "data": [1, 2]}]}'),
            ('chart', '{"chart_type": "pie", "labels": ["a"], "datasets": [{"label": "x", "data": [1]}]}'),
            ('table', '{"columns": [], "rows": []}'),
            ('table', '{"columns": [{"key": "a", "label": "A"}], "rows": ["x"]}'),
            ('kpi', json.dumps({'value': 'x' * 70000})),
        ]
        for widget_type, config in bad_configs:
            with self.subTest(widget_type=widget_type, config=config[:40]):
                with self.assertRaises(ValidationError):
                    Widget.create({**base, 'widget_type': widget_type, 'config': config})

    def test_unknown_provider_is_rejected(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['xammer.dashboard.widget'].create({
                'name': 'X', 'section_id': self.section.id, 'provider': 'nope', 'config': '{"value": 1}'})

    def test_providers_are_discovered(self):
        providers = self.env['xammer.dashboard.provider']._get_providers()
        self.assertIn('sample', providers)
        self.assertIn(('sample', 'Static fixtures (development only)'),
                      self.env['xammer.dashboard.widget']._selection_provider())

    def test_config_is_data_not_code(self):
        payload = "__import__('os').system('touch /tmp/xd_pwned')"
        widget = self.env['xammer.dashboard.widget'].create({
            'name': 'Inject', 'section_id': self.section.id,
            'config': json.dumps({'value': payload, 'format': 'text'})})
        result = widget._get_payload({'date_from': None, 'date_to': None})
        self.assertEqual(result['data']['value'], payload)

    # ------------------------------------------------------------ visibility and access
    def test_group_based_visibility(self):
        self.assertIn(self.dashboard.id, self._nav_ids(self.user_a))
        self.assertNotIn(self.dashboard.id, self._nav_ids(self.user_b))
        self.assertNotIn(self.dashboard_nogroup.id, self._nav_ids(self.user_a))
        admin_ids = self._nav_ids(self.admin_user)
        self.assertLessEqual({self.dashboard.id, self.dashboard_nogroup.id}, admin_ids)

    def test_implied_group_grants_visibility(self):
        parent = self.env['res.groups'].create({'name': 'XD parent', 'implied_ids': [Command.link(self.group_b.id)]})
        self.dashboard.group_ids = [Command.set(self.group_b.ids)]
        self.user_a.group_ids = [Command.link(parent.id)]
        self.assertIn(self.dashboard.id, self._nav_ids(self.user_a))

    def test_unauthorized_direct_reads(self):
        for record in (self.dashboard, self.section, self.kpi):
            with self.subTest(model=record._name):
                with self.assertRaises(AccessError):
                    record.with_user(self.user_b).read(['name'])
                with self.assertRaises(AccessError):
                    record.with_user(self.outsider).read(['name'])
        self.assertFalse(self.env['xammer.dashboard.widget'].with_user(self.user_b).search(
            [('id', '=', self.kpi.id)]))

    def test_unauthorized_rpc(self):
        Section = self.env['xammer.dashboard.section']
        for user in (self.user_b, self.outsider):
            with self.subTest(user=user.login):
                with self.assertRaises(AccessError):
                    Section.with_user(user).get_section_data(self.section.id)
        with self.assertRaises(AccessError):
            self.env['xammer.dashboard'].with_user(self.outsider).get_navigation()
        self.assertNotIn(self.dashboard.id, self._nav_ids(self.user_b))
        with self.assertRaises(AccessError):
            Section.with_user(self.user_a).get_section_data(self.section_nogroup.id)
        with self.assertRaises(AccessError):
            Section.with_user(self.user_a).get_section_data(999999999)

    def test_inactive_dashboard_is_not_served(self):
        self.dashboard.active = False
        with self.assertRaises(AccessError):
            self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)

    def test_users_cannot_configure(self):
        with self.assertRaises(AccessError):
            self.dashboard.with_user(self.user_a).write({'name': 'Hacked'})
        with self.assertRaises(AccessError):
            self.env['xammer.dashboard'].with_user(self.user_a).create({'name': 'X'})
        with self.assertRaises(AccessError):
            self.kpi.with_user(self.user_a).write({'config': '{"value": 9}'})
        with self.assertRaises(AccessError):
            self.section.with_user(self.user_a).unlink()

    def test_invalid_rpc_arguments(self):
        Section = self.env['xammer.dashboard.section'].with_user(self.user_a)
        for bad in ('1', None, [1], True):
            with self.subTest(section_id=bad):
                with self.assertRaises(UserError):
                    Section.get_section_data(bad)
        for filters in ({'date_from': 'yesterday'}, {'date_from': '2026-02-01', 'date_to': '2026-01-01'}, 'x'):
            with self.subTest(filters=filters):
                with self.assertRaises(UserError):
                    Section.get_section_data(self.section.id, filters)

    # ------------------------------------------------------------ data and errors
    def test_payloads(self):
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(
            self.section.id, {'date_from': '2026-01-01', 'date_to': '2026-01-31'})
        by_name = {w['name']: w for w in data['widgets']}
        self.assertEqual(by_name['K']['data']['value'], 5)
        self.assertEqual(by_name['C']['data']['labels'], ['a', 'b'])
        self.assertEqual(by_name['T']['data']['rows'], [{'k': 'v'}])
        for widget in data['widgets']:
            self.assertNotIn('is_sample', widget['data'], "No 'sample' marker reaches the interface")
            self.assertFalse(widget['error'])

    def test_failing_widget_does_not_break_section(self):
        sample = type(self.env['xammer.dashboard.provider.sample'])
        original = sample._get_data

        def flaky(model, widget_type, config, filters):
            if widget_type == 'chart':
                raise RuntimeError("secret internal detail")
            return original(model, widget_type, config, filters)

        with patch.object(sample, '_get_data', flaky), self.assertLogs(
                'odoo.addons.xammer_dashboard.models.widget', level='ERROR'):
            data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        by_name = {w['name']: w for w in data['widgets']}
        self.assertTrue(by_name['C']['error'])
        self.assertNotIn('secret', by_name['C']['error'])
        self.assertIsNone(by_name['C']['data'])
        self.assertEqual(by_name['K']['data']['value'], 5)

    def test_provider_access_error_is_reported_per_widget(self):
        sample = type(self.env['xammer.dashboard.provider.sample'])

        def denied(model, widget_type, config, filters):
            raise AccessError("Sensitive model details")

        with patch.object(sample, '_get_data', denied):
            data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertTrue(all(w['error'] and 'Sensitive' not in w['error'] for w in data['widgets']))

    # ------------------------------------------------------------ production safety
    def test_core_ships_no_fixture_data(self):
        """Installing the core addon creates no dashboard, section or widget."""
        from odoo.modules.module import Manifest
        manifest = Manifest.for_addon('xammer_dashboard')
        for path in list(manifest['data']) + list(manifest.get('demo', [])):
            self.assertFalse(path.startswith('data/'), "Fixture or demo data must live in xammer_dashboard_dev")
            self.assertNotIn('sample', path)
        self.assertNotIn('xammer_dashboard_dev', manifest['depends'])

    def test_static_provider_is_off_by_default(self):
        """Without the development switch, fixtures cannot be displayed or selected."""
        self.env['ir.config_parameter'].sudo().set_param('xammer_dashboard.development_data', False)
        self.assertNotIn('sample', self.env['xammer.dashboard.provider']._get_providers())
        self.assertNotIn('sample', dict(self.env['xammer.dashboard.widget']._selection_provider()))
        payload = self.kpi._get_payload({'date_from': None, 'date_to': None})
        self.assertIsNone(payload['data'])
        self.assertEqual(payload['error_code'], 'config')
        self.assertIn('not configured', payload['error'])
        with self.assertRaises(ValidationError):
            self.kpi.write({'config': '{"value": 7}'})
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertTrue(all(w['data'] is None and w['error_code'] == 'config' for w in data['widgets']))

    def test_navigation_exposes_category_and_timestamp(self):
        self.dashboard.category = 'Finance'
        nav = self.env['xammer.dashboard'].with_user(self.user_a).get_navigation()
        mine = next(d for d in nav if d['id'] == self.dashboard.id)
        self.assertEqual(mine['category'], 'Finance')
        data = self.env['xammer.dashboard.section'].with_user(self.user_a).get_section_data(self.section.id)
        self.assertTrue(data['generated_at'])

    def test_error_codes(self):
        denied = self.env['xammer.dashboard.provider.sample']
        sample = type(denied)

        def raise_access(model, widget_type, config, filters):
            raise AccessError("secret model detail")

        with patch.object(sample, '_get_data', raise_access):
            payload = self.kpi._get_payload({'date_from': None, 'date_to': None})
        self.assertEqual(payload['error_code'], 'access')
        self.assertNotIn('secret', payload['error'])

    # ------------------------------------------------------------ shared period helper
    def test_period_helper(self):
        from datetime import date
        provider = self.env['xammer.dashboard.provider']
        period = provider._get_period({'date_from': date(2025, 3, 1), 'date_to': date(2025, 3, 31)})
        self.assertEqual((period['days'], period['granularity'], len(period['buckets'])), (31, 'day', 31))
        self.assertEqual(period['prev_end'], period['start'])
        self.assertEqual((period['end'] - period['start']).days, 31)
        self.assertEqual((period['prev_end'] - period['prev_start']).days, 31)
        long = provider._get_period({'date_from': date(2025, 1, 15), 'date_to': date(2025, 4, 30)})
        self.assertEqual((long['granularity'], long['buckets'][0], len(long['buckets'])),
                         ('month', date(2025, 1, 1), 4))
        default = provider._get_period({})
        self.assertEqual(default['days'], 30)
        with self.assertRaises(UserError):
            provider._get_period({'date_from': date(2000, 1, 1), 'date_to': date(2025, 1, 1)})
        tz = provider.with_context(tz='Asia/Kolkata')._get_period({'date_from': date(2025, 3, 1), 'date_to': date(2025, 3, 1)})
        self.assertEqual(tz['start'].isoformat(), '2025-02-28T18:30:00')

