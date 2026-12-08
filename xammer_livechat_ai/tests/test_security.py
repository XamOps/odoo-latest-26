# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

from odoo.addons.xammer_livechat_ai.models import xammer_ai_config


@tagged('post_install', '-at_install', 'xammer_livechat_ai')
class TestSecurity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group = cls.env.ref
        cls.operator = cls.env['res.users'].create({
            'name': 'Op', 'login': 'xammer_sec_op', 'group_ids': [(4, group('im_livechat.im_livechat_group_user').id)]})
        cls.manager = cls.env['res.users'].create({
            'name': 'Mgr', 'login': 'xammer_sec_mgr', 'group_ids': [(4, group('im_livechat.im_livechat_group_manager').id)]})
        cls.admin = cls.env['res.users'].create({
            'name': 'Adm', 'login': 'xammer_sec_adm',
            'group_ids': [(4, group('base.group_system').id), (4, group('base.group_user').id)]})
        cls.public = cls.env.ref('base.public_user')
        channel = cls.env['discuss.channel'].create({'name': 'c', 'channel_type': 'channel'})
        cls.turn = cls.env['xammer.ai.turn'].create({
            'channel_id': channel.id, 'status': 'ok', 'reply': 'r', 'estimated_cost': 0.01, 'total_tokens': 10})
        cls.profile = cls.env['xammer.ai.profile'].create({'name': 'p', 'company_name': 'X'})

    def test_turn_and_cost_access(self):
        with self.assertRaises(AccessError):
            self.turn.with_user(self.operator).read(['status'])
        with self.assertRaises(AccessError):
            self.turn.with_user(self.public).read(['status'])
        self.assertEqual(self.turn.with_user(self.manager).read(['status'])[0]['status'], 'ok')
        with self.assertRaises(AccessError):
            self.turn.with_user(self.manager).read(['estimated_cost'])
        with self.assertRaises(AccessError):
            self.turn.with_user(self.manager).read(['total_tokens'])
        self.assertEqual(self.turn.with_user(self.admin).read(['estimated_cost'])[0]['estimated_cost'], 0.01)
        with self.assertRaises(AccessError):
            self.turn.with_user(self.manager).write({'reply': 'x'})
        report = self.env['xammer.ai.report'].with_user(self.manager)
        report.search([]).read(['ai_reply_count'])
        with self.assertRaises(AccessError):
            report.search([]).read(['estimated_cost'])
        with self.assertRaises(AccessError):
            self.env['xammer.ai.report'].with_user(self.operator).search([])

    def test_knowledge_access(self):
        self.profile.with_user(self.operator).read(['name'])
        with self.assertRaises(AccessError):
            self.profile.with_user(self.operator).write({'name': 'x'})
        self.profile.with_user(self.manager).write({'company_profile': 'ok'})
        with self.assertRaises(AccessError):
            self.profile.with_user(self.public).read(['name'])

    def test_api_key_never_stored_or_exposed(self):
        secret = 'SECRET-KEY-VALUE-123'
        with patch.dict(xammer_ai_config.config.options, {'xammer_gemini_api_key': secret}):
            settings = self.env['res.config.settings'].with_user(self.admin).create({'xammer_model': 'gemini-3.8-flash'})
            self.assertTrue(settings.xammer_api_key_configured)
            settings.execute()
            values = settings.read()[0]
            self.assertNotIn(secret, str(values), 'settings never return the key')
            self.assertFalse(self.env['ir.config_parameter'].sudo().search([('value', 'ilike', secret)]))
            xammer_fields = [f for f in self.env['res.config.settings']._fields if f.startswith('xammer_')]
            self.assertEqual(
                sorted(f for f in xammer_fields if 'key' in f), ['xammer_api_key_configured', 'xammer_api_key_option'],
                'only a yes/no flag and the option name exist; no field holds the key')
            self.assertEqual(values['xammer_api_key_option'], 'xammer_gemini_api_key')
        with patch.dict(xammer_ai_config.config.options, {'xammer_gemini_api_key': ''}):
            self.assertFalse(self.env['res.config.settings'].create({}).xammer_api_key_configured)

    def test_no_key_means_no_ai_call(self):
        with patch.dict(xammer_ai_config.config.options, {'xammer_gemini_api_key': ''}):
            service, settings = self.env['xammer.ai.config']._make_ai_service()
        self.assertIsNone(service.provider)
        self.assertEqual(settings['model'], 'gemini-3.8-flash')
        self.assertEqual(settings['max_conversations_per_day'], 3)

    def test_test_connection_admin_only(self):
        settings = self.env['res.config.settings'].with_user(self.manager).sudo(False)
        with self.assertRaises(AccessError):
            settings.new({}).action_xammer_test_connection()
