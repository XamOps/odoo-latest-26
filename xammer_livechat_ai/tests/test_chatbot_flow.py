# -*- coding: utf-8 -*-
from odoo.tests.common import Opener

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.xammer_livechat_ai.services.providers.base import ProviderError

from .common import XammerLivechatCase


@tagged('post_install', '-at_install', 'xammer_livechat_ai')
class TestChatbotFlow(XammerLivechatCase):

    def test_ai_answers_in_native_livechat(self):
        channel = self.start_session()
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai, 'welcome steps lead to the AI step')
        self.say(channel, 'What do you build?')
        self.assertEqual(len(self.provider.calls), 1)
        self.assertIn('We build websites for clinics.', self.provider.calls[0]['system'], 'knowledge is in the prompt')
        self.assertIn('Answer to: What do you build?', self.bot_texts(channel)[-1])
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai, 'the AI step loops on itself')
        self.assertFalse(channel.livechat_end_dt, 'conversation stays open')
        turn = self.turns(channel)
        self.assertEqual(len(turn), 1)
        self.assertEqual(turn.status, 'ok')
        self.assertEqual(turn.answer_available, 'yes')
        self.assertEqual(turn.user_message_id.body, '<p>What do you build?</p>')
        self.assertEqual((turn.prompt_tokens, turn.output_tokens, turn.total_tokens), (1000, 500, 1500))
        self.assertAlmostEqual(turn.estimated_cost, (1000 * 0.5 + 500 * 2) / 1_000_000, places=6)

    def test_conversation_context(self):
        channel = self.start_session()
        self.say(channel, 'First question about hosting')
        self.say(channel, 'And the price?')
        contents = self.provider.calls[1]['contents']
        texts = [c['text'] for c in contents]
        self.assertIn('First question about hosting', '\n'.join(texts))
        self.assertIn('Answer to: First question about hosting', '\n'.join(texts), 'previous bot replies are context')
        self.assertEqual(contents[-1], {'role': 'user', 'text': 'And the price?'})

    def test_reply_is_escaped_plain_text(self):
        self.provider.handler = lambda text: {'reply': '<b>Hi</b><script>alert(1)</script>'}
        channel = self.start_session()
        self.say(channel, 'hello')
        body = self.bot_texts(channel)[-1]
        self.assertNotIn('<script>', body)
        self.assertIn('&lt;script&gt;', body)

    def test_unknown_question_logged_and_routed_to_contact(self):
        self.provider.handler = lambda text: {'reply': "I don't have that information.", 'answer_available': False,
                                              'needs_follow_up': True}
        channel = self.start_session()
        self.say(channel, 'What is the price of a custom ERP?')
        turn = self.turns(channel)
        self.assertTrue(turn.is_unanswered)
        self.assertEqual(channel.chatbot_current_step_id, self.step_contact)
        self.assertEqual(channel.xammer_contact_stage, 'name')

    def test_contact_capture_after_three_messages_and_lead(self):
        channel = self.start_session()
        self.say(channel, 'one')
        self.say(channel, 'two')
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai)
        self.say(channel, 'three')
        self.assertEqual(channel.chatbot_current_step_id, self.step_contact, 'capture starts after 3 answers')
        texts = self.bot_texts(channel)
        self.assertIn('A few details please.', texts[-2])
        self.assertIn('full name', texts[-1])

        # invalid input is refused and the same question is asked again, without calling the AI
        calls = len(self.provider.calls)
        self.say(channel, 'skip')
        self.assertEqual(channel.xammer_contact_stage, 'name')
        self.assertIn('Please enter your full name', self.bot_texts(channel)[-1])
        self.say(channel, 'Jane Doe')
        self.say(channel, 'not-an-email')
        self.assertEqual(channel.xammer_contact_stage, 'email')
        self.say(channel, 'jane@example.com')
        self.say(channel, '12')
        self.assertEqual(channel.xammer_contact_stage, 'phone')
        self.say(channel, '+1 415 555 0100')
        self.say(channel, 'Acme Clinics')
        self.assertIn('1. Web design', self.bot_texts(channel)[-1], 'services are listed')
        self.say(channel, '1')
        self.assertEqual(len(self.provider.calls), calls, 'contact capture never calls the AI')
        self.assertEqual(channel.xammer_contact_stage, 'done')
        self.assertEqual(channel.chatbot_current_step_id, self.step_lead)

        leads = self.env['crm.lead'].sudo().search([('origin_channel_id', '=', channel.id)])
        self.assertEqual(len(leads), 1)
        self.assertRecordValues(leads, [{
            'contact_name': 'Jane Doe', 'email_from': 'jane@example.com', 'phone': '+14155550100',
            'partner_name': 'Acme Clinics', 'xammer_required_service': 'Web design', 'xammer_capture': True,
            'name': 'Web design - Acme Clinics',
        }])
        self.assertIn('Web design', leads.description)
        self.assertFalse(channel.livechat_end_dt)

        # no operator: the next trigger continues with the AI after the lead (native flow)
        self.trigger(channel)
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai_after)
        self.assertIn('Anything else?', self.bot_texts(channel)[-1])
        calls = len(self.provider.calls)
        self.provider.handler = lambda text: {'wants_contact': True}
        self.say(channel, 'Can you send me a quote?')
        self.assertEqual(len(self.provider.calls), calls + 1)
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai_after, 'no second capture once a lead exists')

    def test_contact_progress_survives_refresh(self):
        self.provider.handler = lambda text: {'wants_contact': True}
        channel = self.start_session()
        self.say(channel, 'I want a quote')
        self.say(channel, 'Jane Doe')
        # a page refresh does not touch the server state; only the next visitor message continues
        self.env.invalidate_all()
        self.assertEqual(channel.xammer_contact_stage, 'email')
        self.assertEqual(channel.xammer_contact_values, {'name': 'Jane Doe'})
        self.trigger(channel)  # restored widget re-triggering without a new message
        self.assertEqual(channel.xammer_contact_stage, 'email', 'a duplicate trigger is ignored')
        self.say(channel, 'jane@example.com')
        self.assertEqual(channel.xammer_contact_stage, 'phone')

    def test_lead_is_assigned_to_sales_team_leader(self):
        leader = self.env['res.users'].create({'name': 'Team Leader', 'login': 'xammer_team_leader'})
        team = self.env['crm.team'].create({'name': 'Chat Team', 'user_id': leader.id})
        self.step_lead.crm_team_id = team
        channel = self.start_session()
        for text in ('one', 'two', 'three', 'Jane Doe', 'jane@example.com', '+1 415 555 0100', 'Acme Clinics', '1'):
            self.say(channel, text)
        lead = self.env['crm.lead'].sudo().search([('origin_channel_id', '=', channel.id)])
        self.assertEqual(len(lead), 1)
        self.assertEqual(lead.team_id, team)
        self.assertEqual(lead.user_id, leader)

    def test_lead_stays_unassigned_without_team_leader(self):
        team = self.env['crm.team'].create({'name': 'No Leader Team', 'user_id': False})
        self.step_lead.crm_team_id = team
        channel = self.start_session()
        for text in ('one', 'two', 'three', 'Jane Doe', 'jane@example.com', '+1 415 555 0100', 'Acme Clinics', '1'):
            self.say(channel, text)
        lead = self.env['crm.lead'].sudo().search([('origin_channel_id', '=', channel.id)])
        self.assertEqual(len(lead), 1)
        self.assertFalse(lead.user_id)

    def test_conversation_is_named_after_the_visitor(self):
        channel = self.start_session()
        guest = channel.livechat_customer_guest_ids
        self.assertEqual(len(guest), 1)
        for text in ('one', 'two', 'three'):
            self.say(channel, text)
        self.assertNotEqual(channel.name, 'Jane Doe')
        self.say(channel, 'Jane Doe')
        self.assertEqual(guest.name, 'Jane Doe')
        self.assertEqual(channel.name, 'Jane Doe')

    def test_duplicate_lead_prevention(self):
        self.provider.handler = lambda text: {'wants_contact': True}
        channel = self.start_session()
        self.say(channel, 'I want a quote')
        self.complete_contact(channel)
        lead = self.env['crm.lead'].sudo().search([('origin_channel_id', '=', channel.id)])
        self.assertEqual(len(lead), 1)
        # running the lead step again for the same conversation updates the same lead
        channel.xammer_contact_values = dict(channel.xammer_contact_values, phone='+14155550199')
        again = self.step_lead.sudo()._process_step_create_lead(channel)
        self.assertEqual(again, lead)
        self.assertEqual(lead.phone, '+14155550199')
        self.assertEqual(self.env['crm.lead'].sudo().search_count([('origin_channel_id', '=', channel.id)]), 1)
        # database constraint as a backstop
        with mute_logger('odoo.sql_db'), self.assertRaises(Exception):
            with self.env.cr.savepoint():
                self.env['crm.lead'].sudo().create({'name': 'dup', 'origin_channel_id': channel.id, 'xammer_capture': True})
        # native leads from the same chat (no xammer flag) are not blocked
        self.env['crm.lead'].sudo().create({'name': 'manual', 'origin_channel_id': channel.id})

    def test_human_request_without_lead_goes_to_mandatory_capture(self):
        channel = self.start_session()
        self.say(channel, 'Can I talk to a human please?')
        self.assertEqual(self.turns(channel).wants_human, True)
        self.assertEqual(channel.chatbot_current_step_id, self.step_contact)

    def test_human_request_after_lead_uses_native_forward(self):
        self.provider.handler = lambda text: {'wants_contact': True}
        channel = self.start_session()
        self.say(channel, 'quote please')
        self.complete_contact(channel)
        self.trigger(channel)
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai_after)
        self.provider.handler = None
        self.say(channel, 'I want to speak with someone')
        self.assertEqual(channel.chatbot_current_step_id, self.step_forward)
        self.assertEqual(channel.livechat_failure, 'no_agent', 'native forward ran; nobody available')
        self.trigger(channel)
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai_none, 'chat continues, not closed')
        self.assertFalse(channel.livechat_end_dt)

    def test_operator_takeover_stops_ai(self):
        channel = self.start_session()
        self.say(channel, 'hello')
        operator = self.env['res.users'].create({
            'name': 'Operator', 'login': 'xammer_operator',
            'group_ids': [(4, self.env.ref('im_livechat.im_livechat_group_user').id)],
        })
        channel._add_members(users=operator, create_member_params={'livechat_member_type': 'agent'})
        self.env.invalidate_all()
        calls = len(self.provider.calls)
        bot_count = len(self.bot_texts(channel))
        result = self.say(channel, 'are you there?')
        self.assertEqual(len(self.provider.calls), calls, 'no AI call after a human joined')
        self.assertEqual(len(self.bot_texts(channel)), bot_count, 'the bot does not answer')
        self.assertFalse(channel.livechat_end_dt, 'the conversation is not closed')
        steps = result['ChatbotStep'] if isinstance(result.get('ChatbotStep'), list) else [result.get('ChatbotStep')]
        self.assertTrue(any(s and s.get('operatorFound') for s in steps), 'widget is told a human took over')

    def test_ai_message_limit(self):
        self.step_ai.write({'xammer_max_ai_messages': 2, 'xammer_contact_after': 0})
        channel = self.start_session()
        self.say(channel, 'one')
        self.say(channel, 'two')
        self.say(channel, 'three')
        self.assertEqual(len(self.provider.calls), 2, 'no AI call after the limit')
        self.assertEqual(self.turns(channel)[-1].status, 'limit_reached')
        self.assertEqual(channel.chatbot_current_step_id, self.step_contact, 'contact capture remains available')
        self.assertTrue(any('chat limit' in b for b in self.bot_texts(channel)))
        # direct posts to the native endpoint cannot buy more AI calls
        self.say(channel, 'Jane Doe')
        self.assertEqual(len(self.provider.calls), 2)

    def test_daily_conversation_limit(self):
        self.env['ir.config_parameter'].sudo().set_param('xammer_livechat_ai.max_conversations_per_day', '2')
        first = self.start_session()
        self.say(first, 'hello')
        self.start_session()
        with mute_logger('odoo.http'), self.assertRaises(Exception) as ctx:
            self.start_session()
        self.assertIn('UserError', str(ctx.exception))
        with mute_logger('odoo.http'), self.assertRaises(Exception):
            self.start_session(persisted=False)  # also refused when the window opens
        # another visitor is not affected
        self.opener = Opener(self)
        self.start_session()

    def test_turn_idempotency(self):
        channel = self.start_session()
        self.say(channel, 'hello')
        bot_count = len(self.bot_texts(channel))
        # a second trigger for the same visitor message (other tab / client retry): no AI call, no reply
        self.trigger(channel)
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(len(self.bot_texts(channel)), bot_count)
        self.assertEqual(len(self.turns(channel)), 1)

    def test_retry_of_same_request_reuses_answer(self):
        channel = self.start_session()
        self.post(channel, 'hello')
        self.env.invalidate_all()
        step = self.step_ai.sudo().with_context(xammer_request_token='request-1')
        first = step._xammer_ai_process_answer(channel)
        # simulate Odoo retrying the whole request after a serialization failure
        self.env.cr.precommit.data.pop('xammer_livechat_ai.pending', None)
        second = step._xammer_ai_process_answer(channel)
        self.assertEqual(first, second)
        self.assertEqual(len(self.provider.calls), 1, 'Gemini is called once per visitor message')
        pending = self.env.cr.precommit.data['xammer_livechat_ai.pending'][channel.id]
        self.assertIn('Answer to: hello', pending['reply'], 'the stored answer is reused')
        # another request token for the same message is not the owner and must not post
        other = self.step_ai.sudo().with_context(xammer_request_token='request-2')
        other._xammer_ai_process_answer(channel)
        self.assertTrue(self.env.cr.precommit.data['xammer_livechat_ai.pending'][channel.id].get('skip'))
        self.env.cr.precommit.data.pop('xammer_livechat_ai.pending', None)

    def test_ai_failure_does_not_break_livechat(self):
        self.provider.handler = lambda text: ProviderError('rate_limited', 'Gemini rate limit (429)')
        channel = self.start_session()
        self.say(channel, 'hello')
        turn = self.turns(channel)
        self.assertEqual(turn.status, 'rate_limited')
        self.assertTrue(turn.is_failure)
        self.assertIn("can't answer right now", self.bot_texts(channel)[-1])
        self.assertEqual(channel.chatbot_current_step_id, self.step_ai)
        self.say(channel, 'hello again')
        self.assertEqual(channel.chatbot_current_step_id, self.step_contact, 'after 2 failures the visitor reaches the team')
        self.assertFalse(channel.livechat_end_dt)

    def test_visitor_cannot_trigger_another_conversation(self):
        channel = self.start_session()
        self.post(channel, 'hello')
        self.opener = Opener(self)  # another visitor, no guest cookie of the first one
        self.trigger(channel)
        self.assertEqual(len(self.provider.calls), 0)
        self.assertFalse(self.turns(channel))
    def test_chatbot_lead_has_chatbot_medium(self):
        """Source tracking: the lead carries the Website Chatbot medium, set at creation."""
        self.provider.handler = lambda text: {'wants_contact': True}
        channel = self.start_session()
        self.say(channel, 'I want a quote')
        self.complete_contact(channel)
        lead = self.env['crm.lead'].sudo().search([('origin_channel_id', '=', channel.id)])
        self.assertEqual(lead.medium_id, self.env.ref('xammer_livechat_ai.utm_medium_website_chatbot'))
        self.assertNotEqual(lead.medium_id, self.env.ref('utm.utm_medium_website'))
