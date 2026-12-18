# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.tools import html2plaintext

from odoo.addons.mail.tools.discuss import Store

from .chatbot_script import XAMMER_STEP_TYPES
from ..services.validation import FIELDS

CONTACT_STAGES = [(f, f.capitalize()) for f in FIELDS] + [('done', 'Done')]


class DiscussChannel(models.Model):
    _inherit = 'discuss.channel'

    # Contact capture state (persisted so a page refresh resumes at the same question)
    xammer_contact_stage = fields.Selection(CONTACT_STAGES, 'Contact Capture Stage', readonly=True, copy=False)
    xammer_contact_values = fields.Json('Captured Contact Values', readonly=True, copy=False, groups='base.group_user')
    xammer_contact_last_message_id = fields.Integer(readonly=True, copy=False, groups='base.group_user')
    xammer_ai_failure_streak = fields.Integer('Consecutive AI Failures', readonly=True, copy=False, groups='base.group_user')
    xammer_ai_turn_ids = fields.One2many('xammer.ai.turn', 'channel_id', 'AI Turns', groups='im_livechat.im_livechat_group_manager')

    # ------------------------------------------------------------------
    # Helpers. All are called on sudo() records from chatbot step code.
    # ------------------------------------------------------------------
    def _xammer_bot_partner(self):
        self.ensure_one()
        return self.chatbot_current_step_id.chatbot_script_id.operator_partner_id

    def _xammer_human_present(self):
        """True once a human operator is (or was) a member: the AI must stay silent from then on."""
        self.ensure_one()
        return bool(self.livechat_agent_history_ids)

    def _xammer_comment_messages(self):
        self.ensure_one()
        return self.env['mail.message'].sudo().search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', self.id),
            ('message_type', '=', 'comment'),
        ], order='id asc')

    def _xammer_last_visitor_message(self, bot_partner):
        """Latest comment written by the visitor (guest or partner, but not the bot or an agent)."""
        self.ensure_one()
        agents = self.livechat_agent_partner_ids
        return self.env['mail.message'].sudo().search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', self.id),
            ('message_type', '=', 'comment'),
            ('author_id', 'not in', (bot_partner | agents).ids),
        ], order='id desc', limit=1)

    def _xammer_history(self, bot_partner, up_to_message, limit=20):
        """Last ``limit`` messages up to and including ``up_to_message``, oldest first, as plain text."""
        self.ensure_one()
        messages = self.env['mail.message'].sudo().search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', self.id),
            ('message_type', '=', 'comment'),
            ('id', '<=', up_to_message.id),
        ], order='id desc', limit=limit)
        history = []
        for message in reversed(messages):
            text = html2plaintext(message.body or '').strip()
            if not text:
                continue
            history.append({'role': 'assistant' if message.author_id == bot_partner else 'user', 'text': text})
        return history

    def _xammer_ai_call_count(self):
        """AI calls already made in this conversation (the per-conversation cap counts these)."""
        self.ensure_one()
        return self.env['xammer.ai.turn'].sudo().search_count([('channel_id', '=', self.id), ('ai_called', '=', True)])

    def _xammer_answered_count(self, exclude_turn_id=None):
        """AI-answered visitor messages, excluding ``exclude_turn_id``.

        The current turn is written in its own transaction, which the request transaction may not see (REPEATABLE
        READ snapshot), so callers exclude it explicitly and add it themselves.
        """
        self.ensure_one()
        domain = [('channel_id', '=', self.id), ('status', '=', 'ok')]
        if exclude_turn_id:
            domain.append(('id', '!=', exclude_turn_id))
        return self.env['xammer.ai.turn'].sudo().search_count(domain)

    def _xammer_lead(self):
        self.ensure_one()
        return self.env['crm.lead'].sudo().with_context(active_test=False).search(
            [('origin_channel_id', '=', self.id)], order='xammer_capture desc, id asc', limit=1)

    def _xammer_step_message(self, step):
        """Latest bot message linked to ``step`` in this channel (used to address the step on the client)."""
        self.ensure_one()
        bot = step.chatbot_script_id.operator_partner_id
        chatbot_messages = self.chatbot_message_ids.filtered(
            lambda m: m.script_step_id == step and m.mail_message_id.author_id == bot
        ).sorted('id', reverse=True)
        return chatbot_messages[:1].mail_message_id

    def _xammer_send_operator_found(self, step, data_id=None):
        """Tell the visitor's widget that a human took over, so it stops running the AI step.

        Mirrors the native ``_add_next_step_message_to_store`` notification and resolves a pending
        ``/chatbot/step/trigger`` data request when ``data_id`` is given.
        """
        self.ensure_one()
        step_message = self._xammer_step_message(step)
        if data_id is not None:
            # the pending data request belongs to the caller (visitor guest/partner), like in the native route
            partner, guest = self.env['res.partner']._get_current_persona()
            store = Store(bus_channel=partner or guest or self)
        else:
            store = Store(bus_channel=self)
        values = {
            'id': (step.id, step_message.id),
            'scriptStep': step.id,
            'message': step_message.id,
            'operatorFound': True,
        }
        store.add_model_values('ChatbotStep', values)
        if data_id is not None:
            store.data_id = data_id
            store.resolve_data_request(chatbot_step={'scriptStep': step.id, 'message': step_message.id})
        store.bus_send()
        return store

    def write(self, vals):
        result = super().write(vals)
        if 'xammer_contact_values' in vals:
            for channel in self.filtered(lambda c: c.channel_type == 'livechat'):
                channel.sudo()._xammer_apply_visitor_name()
        return result

    def _xammer_apply_visitor_name(self):
        """Name the conversation after the visitor once they gave their name.

        Anonymous visitors are guests called "Visitor"; the guest and the conversation get the
        given name. Logged-in customers (partners) are never renamed here.
        """
        self.ensure_one()
        name = ((self.xammer_contact_values or {}).get('name') or '').strip()
        if not name:
            return
        guests = self.livechat_customer_guest_ids
        if not guests:
            return
        for guest in guests.filtered(lambda g: g.name != name):
            guest.name = name
        if self.name != name:
            self.name = name

    def _add_members(self, **kwargs):
        members = super()._add_members(**kwargs)
        # A human operator joined a conversation run by a Xammer AI step: stop the AI on the visitor side now.
        for channel in members.channel_id.filtered(lambda c: c.channel_type == 'livechat'):
            channel_sudo = channel.sudo()
            step = channel_sudo.chatbot_current_step_id
            if (
                step.step_type in XAMMER_STEP_TYPES
                and members.filtered(lambda m: m.channel_id == channel and m.livechat_member_type == 'agent')
            ):
                channel_sudo._xammer_send_operator_found(step)
        return members
