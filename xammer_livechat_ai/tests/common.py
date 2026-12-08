# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

from odoo.tests import HttpCase

from odoo.addons.xammer_livechat_ai.models.xammer_ai_config import XammerAiConfig
from odoo.addons.xammer_livechat_ai.services.ai_service import AiService
from odoo.addons.xammer_livechat_ai.services.providers.base import AiProvider, ProviderError, ProviderResult, Usage


class ScriptedProvider(AiProvider):
    """Test double: ``handler(latest_visitor_text)`` returns a dict merged into the default answer, or a ProviderError."""
    code = 'scripted'

    def __init__(self):
        self.calls = []
        self.handler = None

    def generate(self, system, contents, response_schema=None, timeout=20.0):
        self.calls.append({'system': system, 'contents': contents})
        latest = contents[-1]['text'] if contents else ''
        extra = self.handler(latest) if self.handler else None
        if isinstance(extra, ProviderError):
            raise extra
        data = {'reply': 'Answer to: %s' % latest[:60], 'answer_available': True, 'needs_follow_up': False,
                'wants_contact': False, 'wants_human': False}
        data.update(extra or {})
        return ProviderResult(text=json.dumps(data), model='fake-model', usage=Usage(1000, 500, 1500))


class XammerLivechatCase(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        ICP = env['ir.config_parameter'].sudo()
        ICP.set_param('xammer_livechat_ai.price_input_per_1m', '0.5')
        ICP.set_param('xammer_livechat_ai.price_output_per_1m', '2')
        ICP.set_param('xammer_livechat_ai.max_conversations_per_day', '3')
        cls.profile = env['xammer.ai.profile'].create({
            'name': 'Test profile',
            'company_name': 'Xammer',
            'company_profile': 'We build websites for clinics.',
            'service_ids': [(0, 0, {'name': 'Web design'}), (0, 0, {'name': 'Cloud hosting'})],
            'faq_ids': [(0, 0, {'question': 'Do you offer SEO?', 'answer': 'Yes.', 'keywords': 'google'})],
        })
        cls.script = env['chatbot.script'].create({'title': 'Xammer Test Bot'})
        Step = env['chatbot.script.step']
        cls.step_welcome, cls.step_ai, cls.step_contact, cls.step_lead, cls.step_ai_after, cls.step_forward, cls.step_ai_none = Step.create([
            {'chatbot_script_id': cls.script.id, 'sequence': 10, 'step_type': 'text', 'message': 'Hello!'},
            {'chatbot_script_id': cls.script.id, 'sequence': 20, 'step_type': 'xammer_ai', 'message': 'Ask me anything.',
             'xammer_profile_id': cls.profile.id, 'xammer_contact_after': 3, 'xammer_max_ai_messages': 15},
            {'chatbot_script_id': cls.script.id, 'sequence': 30, 'step_type': 'xammer_contact',
             'message': 'A few details please.', 'xammer_profile_id': cls.profile.id},
            {'chatbot_script_id': cls.script.id, 'sequence': 40, 'step_type': 'create_lead_and_forward',
             'message': 'Connecting you.'},
            {'chatbot_script_id': cls.script.id, 'sequence': 50, 'step_type': 'xammer_ai',
             'message': 'Anything else?', 'xammer_profile_id': cls.profile.id, 'xammer_contact_after': 0},
            {'chatbot_script_id': cls.script.id, 'sequence': 60, 'step_type': 'forward_operator',
             'message': 'Let me find someone.'},
            {'chatbot_script_id': cls.script.id, 'sequence': 70, 'step_type': 'xammer_ai',
             'message': 'Nobody is available right now.', 'xammer_profile_id': cls.profile.id, 'xammer_contact_after': 0},
        ])
        cls.step_ai.write({'xammer_contact_step_id': cls.step_contact.id, 'xammer_handover_step_id': cls.step_forward.id})
        cls.step_contact.xammer_next_step_id = cls.step_lead
        (cls.step_ai_after | cls.step_ai_none).xammer_handover_step_id = cls.step_forward
        cls.livechat = env['im_livechat.channel'].create({
            'name': 'Xammer Test Channel',
            'user_ids': [(6, 0, [])],  # no operator available unless a test adds one
            'rule_ids': [(0, 0, {'chatbot_script_id': cls.script.id})],
        })
        cls.bot = cls.script.operator_partner_id

    def setUp(self):
        super().setUp()
        self.provider = ScriptedProvider()
        provider = self.provider

        def fake_make(config_self):
            return AiService(provider, timeout=5), XammerAiConfig._settings(config_self)

        patcher = patch.object(XammerAiConfig, '_make_ai_service', fake_make)
        patcher.start()
        self.addCleanup(patcher.stop)

    # ------------------------------------------------------------------
    def start_session(self, persisted=True):
        data = self.make_jsonrpc_request('/im_livechat/get_session', {
            'channel_id': self.livechat.id, 'chatbot_script_id': self.script.id, 'persisted': persisted,
        })
        self.env.invalidate_all()
        return self.env['discuss.channel'].sudo().browse(data['channel_id'])

    def post(self, channel, text):
        self.make_jsonrpc_request('/mail/message/post', {
            'thread_model': 'discuss.channel', 'thread_id': channel.id,
            'post_data': {'body': text, 'message_type': 'comment', 'subtype_xmlid': 'mail.mt_comment'},
        })

    def trigger(self, channel):
        result = self.make_jsonrpc_request('/chatbot/step/trigger', {'channel_id': channel.id})
        self.env.invalidate_all()
        return result

    def say(self, channel, text):
        self.post(channel, text)
        return self.trigger(channel)

    def bot_texts(self, channel):
        messages = self.env['mail.message'].sudo().search(
            [('model', '=', 'discuss.channel'), ('res_id', '=', channel.id), ('author_id', '=', self.bot.id),
             ('message_type', '=', 'comment')], order='id asc')
        return [m.body for m in messages]

    def turns(self, channel):
        return self.env['xammer.ai.turn'].sudo().search([('channel_id', '=', channel.id)], order='id asc')

    def complete_contact(self, channel):
        for answer in ('Jane Doe', 'jane@example.com', '+1 415 555 0100', 'Acme Clinics', '1'):
            self.say(channel, answer)
