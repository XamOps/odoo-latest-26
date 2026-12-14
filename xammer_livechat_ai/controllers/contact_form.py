# -*- coding: utf-8 -*-
"""Contact form shown in the chat window during the "Contact Capture (Xammer)" step.

Same authentication and access checks as the native chatbot routes (``auth="public"``, guest cookie): the
conversation is looked up with the visitor's own environment, so a visitor can only reach their own chat.
When the widget is embedded on another site, the ``/cors/`` variants authenticate the visitor with the guest token,
like the native ``/chatbot/cors/*`` routes (see static/src/embed/routing_map.js).
"""
from odoo import http
from odoo.http import request

from odoo.addons.im_livechat.tools.misc import force_guest_env
from odoo.addons.mail.tools.discuss import add_guest_to_context


class XammerContactFormController(http.Controller):

    def _xammer_form_step(self, channel_id):
        """(channel sudo, contact step) when the form can be used in this conversation, else (None, None)."""
        channel = request.env['discuss.channel'].search([('id', '=', int(channel_id))])
        if not channel:
            return None, None
        # sudo: discuss.channel / chatbot.script.step - the visitor's own conversation and its current step
        channel_sudo = channel.sudo()
        step = channel_sudo.chatbot_current_step_id
        if not step or not step._xammer_form_available(channel_sudo):
            return None, None
        return channel_sudo, step

    @http.route('/xammer_livechat_ai/contact/form', type='jsonrpc', auth='public')
    @add_guest_to_context
    def contact_form(self, channel_id):
        channel, step = self._xammer_form_step(channel_id)
        if not step:
            return {'enabled': False}
        return {'enabled': True, 'step_id': step.id, 'fields': step._xammer_form_definition(channel)}

    @http.route('/xammer_livechat_ai/contact/submit', type='jsonrpc', auth='public')
    @add_guest_to_context
    def contact_submit(self, channel_id, values):
        channel, step = self._xammer_form_step(channel_id)
        if not step:
            return {'ok': False, 'closed': True}
        if not isinstance(values, dict):
            values = {}
        errors = step._xammer_form_submit(channel, values)
        if errors:
            return {'ok': False, 'errors': errors}
        return {'ok': True, 'values': channel.xammer_contact_values}

    @http.route('/xammer_livechat_ai/cors/contact/form', type='jsonrpc', auth='public', cors='*')
    def cors_contact_form(self, guest_token, channel_id):
        force_guest_env(guest_token)
        return self.contact_form(channel_id)

    @http.route('/xammer_livechat_ai/cors/contact/submit', type='jsonrpc', auth='public', cors='*')
    def cors_contact_submit(self, guest_token, channel_id, values):
        force_guest_env(guest_token)
        return self.contact_submit(channel_id, values)
