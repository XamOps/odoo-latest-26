# -*- coding: utf-8 -*-
"""Overrides of two native public Live Chat routes. No new public route is added.

* ``/im_livechat/get_session``  daily conversation cap per website visitor (server-side, locked)
* ``/chatbot/step/trigger``     stop the AI steps once a human operator is in the conversation, instead of letting
                                the native code close the conversation

Both keep the native authentication (``auth="public"``, guest cookie) and access checks: the channel is looked up
with the visitor's own environment, so a visitor can only reach their own conversations.
"""
from datetime import timedelta

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.im_livechat.controllers.chatbot import LivechatChatbotScriptController
from odoo.addons.mail.tools.discuss import add_guest_to_context
from odoo.addons.website_livechat.controllers.main import WebsiteLivechat

from ..models.chatbot_script import XAMMER_STEP_TYPES


class XammerLivechatController(WebsiteLivechat):

    @http.route()
    @add_guest_to_context
    def get_session(self, channel_id, previous_operator_id=None, chatbot_script_id=None, persisted=True, **kwargs):
        self._xammer_check_daily_limit(channel_id, persisted)
        return super().get_session(
            channel_id, previous_operator_id=previous_operator_id, chatbot_script_id=chatbot_script_id,
            persisted=persisted, **kwargs,
        )

    def _xammer_check_daily_limit(self, channel_id, persisted):
        # sudo: im_livechat.channel - public visitors may start sessions on any channel (native behaviour)
        livechat_channel = request.env['im_livechat.channel'].sudo().browse(int(channel_id)).exists()
        if not livechat_channel:
            return
        xammer_scripts = livechat_channel.rule_ids.chatbot_script_id.filtered('xammer_enabled')
        if not xammer_scripts:
            return  # channel not served by the Xammer AI: native behaviour, no limit
        limit = request.env['xammer.ai.config']._settings()['max_conversations_per_day']
        if not limit:
            return
        visitor = request.env['website.visitor']._get_visitor_from_request()
        guest = request.env['mail.guest']._get_guest_from_context()
        if visitor:
            table, record_id = 'website_visitor', visitor.id
            identity = [('livechat_visitor_id', '=', visitor.id)]
        elif guest:
            table, record_id = 'mail_guest', guest.id
            identity = [('channel_member_ids.guest_id', '=', guest.id)]
        elif not request.env.user._is_public():
            table, record_id = 'res_partner', request.env.user.partner_id.id
            identity = [('channel_member_ids.partner_id', '=', record_id)]
        else:
            return  # first contact ever: no identity yet, nothing to count
        if persisted:
            # Serialize session creation per visitor. A no-op UPDATE (not just a row lock) makes a concurrent
            # request fail with a serialization error under REPEATABLE READ; Odoo retries it and then counts
            # the conversation created by the first request, so the cap cannot be exceeded.
            request.env.cr.execute(
                'UPDATE %s SET write_date = write_date WHERE id = %%s' % table, [record_id])
        since = fields.Datetime.now() - timedelta(hours=24)
        # sudo: discuss.channel - counting the visitor's own sessions of this channel
        count = request.env['discuss.channel'].sudo().search_count([
            ('channel_type', '=', 'livechat'),
            ('livechat_channel_id', '=', livechat_channel.id),
            ('create_date', '>=', since),
        ] + identity)
        if count >= limit:
            profile = xammer_scripts.script_step_ids.xammer_profile_id[:1]
            raise UserError(
                (profile.daily_limit_text if profile else '')
                or request.env._("You've reached today's limit for new conversations. Please try again later.")
            )


class XammerChatbotController(LivechatChatbotScriptController):

    @http.route()
    @add_guest_to_context
    def chatbot_trigger_step(self, channel_id, chatbot_script_id=None, data_id=None):
        # Same lookup as the native route: record rules limit it to the visitor's own conversation
        discuss_channel = request.env['discuss.channel'].search([('id', '=', channel_id)])
        if discuss_channel:
            # sudo: discuss.channel - reading the current step and members of the visitor's own conversation
            channel_sudo = discuss_channel.sudo()
            step = channel_sudo.chatbot_current_step_id
            if step.step_type in XAMMER_STEP_TYPES and channel_sudo._xammer_human_present():
                # Native code would treat "no next step" as the end and close the chat. Keep it open and
                # tell the widget a human took over, so AI and operator never answer at the same time.
                return channel_sudo._xammer_send_operator_found(step, data_id=data_id).get_result()
        return super().chatbot_trigger_step(channel_id, chatbot_script_id=chatbot_script_id, data_id=data_id)
