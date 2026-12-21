# -*- coding: utf-8 -*-
"""Two chatbot step types plugged into the native Live Chat chatbot engine.

Native flow (im_livechat ``/chatbot/step/trigger``, run after each visitor message):
    next_step = current_step._process_answer(channel, last_visitor_body)
    channel.chatbot_current_step_id = next_step
    posted_message = next_step._process_step(channel)

``xammer_ai``       answers with Gemini and returns itself (loop) until contact capture, handover or the cap.
``xammer_contact``  asks name, email, phone, company, service one by one (validated, persisted) and then returns
                    the next step (normally the native ``create_lead_and_forward``).

``_process_answer`` decides and stores what to post in a per-transaction buffer; ``_process_step`` posts it with
the native bot helper. The buffer lives in ``cr.precommit.data`` so a rolled-back (retried) request starts clean.
"""
import logging

from odoo import api, fields, models
from odoo.exceptions import ConcurrencyError, UserError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools import html2plaintext, is_html_empty, plaintext2html

from .chatbot_script import XAMMER_STEP_TYPES
from .xammer_ai_turn import FAILURE_STATUSES, request_token
from ..services.ai_service import TurnResult, estimate_cost
from ..services.validation import FIELDS, next_missing, validate

_logger = logging.getLogger(__name__)

PENDING_KEY = 'xammer_livechat_ai.pending'
#: Consecutive AI failures after which the conversation is routed to contact capture / an operator.
FAILURE_ROUTE_THRESHOLD = 2


def _pending(env):
    return env.cr.precommit.data.setdefault(PENDING_KEY, {})


class ChatbotScriptStep(models.Model):
    _inherit = 'chatbot.script.step'

    step_type = fields.Selection(
        selection_add=[
            ('xammer_ai', 'AI Answer (Xammer)'),
            ('xammer_contact', 'Contact Capture (Xammer)'),
        ],
        ondelete={'xammer_ai': 'cascade', 'xammer_contact': 'cascade'},
    )
    xammer_profile_id = fields.Many2one(
        'xammer.ai.profile', 'Knowledge Profile', ondelete='restrict',
        help='Company knowledge, texts and contact questions used by this step.')
    xammer_contact_after = fields.Integer(
        'Contact Capture After', default=3,
        help='Start contact capture after this many AI-answered visitor messages (0 = only on request).')
    xammer_max_ai_messages = fields.Integer(
        'Max AI Messages', default=15,
        help='Maximum AI calls per conversation. Further messages get the limit reply without calling the AI.')
    xammer_contact_step_id = fields.Many2one(
        'chatbot.script.step', 'Contact Capture Step', ondelete='set null',
        domain="[('chatbot_script_id', '=', chatbot_script_id), ('step_type', '=', 'xammer_contact')]",
        help='Defaults to the first contact capture step after this one.')
    xammer_handover_step_id = fields.Many2one(
        'chatbot.script.step', 'Handover Step', ondelete='set null',
        domain="[('chatbot_script_id', '=', chatbot_script_id), ('step_type', 'in', ('forward_operator', 'create_lead_and_forward'))]",
        help='Used when the visitor asks for a person after their details were captured. '
             'Defaults to the first forward step after this one.')
    xammer_contact_form = fields.Boolean(
        'Show Contact Form', default=True,
        help='Show a form in the chat window (name, email, phone, company, service) next to the questions. '
             'Visitors can fill in the form or answer the questions one by one.')
    xammer_next_step_id = fields.Many2one(
        'chatbot.script.step', 'Next Step After Capture', ondelete='set null',
        domain="[('chatbot_script_id', '=', chatbot_script_id)]",
        help='Defaults to the next step in the script (normally "Create Lead & Forward").')

    _xammer_limits_check = models.Constraint(
        'CHECK((xammer_contact_after IS NULL OR xammer_contact_after >= 0) AND '
        '(xammer_max_ai_messages IS NULL OR xammer_max_ai_messages >= 1))',
        'Contact capture threshold must be 0 or more and the AI message limit at least 1.',
    )

    # ------------------------------------------------------------------
    # Native hooks
    # ------------------------------------------------------------------
    def _is_last_step(self, discuss_channel=False):
        self.ensure_one()
        if self.step_type in XAMMER_STEP_TYPES:
            return False  # both types loop on themselves until they route elsewhere
        return super()._is_last_step(discuss_channel)

    def _process_answer(self, discuss_channel, message_body):
        self.ensure_one()
        if self.step_type == 'xammer_ai':
            return self._xammer_ai_process_answer(discuss_channel.sudo())
        if self.step_type == 'xammer_contact':
            return self._xammer_contact_process_answer(discuss_channel.sudo())
        return super()._process_answer(discuss_channel, message_body)

    def _process_step(self, discuss_channel):
        self.ensure_one()
        channel = discuss_channel.sudo()
        state = _pending(self.env).pop(channel.id, {})
        flushed = self._xammer_post_pending_reply(channel, state)
        if state.get('skip'):
            return flushed or self.env['mail.message']
        if self.step_type == 'xammer_ai':
            if flushed:
                return flushed
            return self._xammer_post(channel, self.message)
        if self.step_type == 'xammer_contact':
            return self._xammer_contact_ask(channel, state) or flushed
        return super()._process_step(discuss_channel) or flushed

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _xammer_profile(self):
        self.ensure_one()
        profile = self.xammer_profile_id
        if not profile:
            # Contact steps may omit the profile: use the one of an AI step of the same script
            profile = self.chatbot_script_id.script_step_ids.filtered('xammer_profile_id')[:1].xammer_profile_id
        return profile or self.env['xammer.ai.profile'].sudo().search([], limit=1)

    def _xammer_post(self, channel, body):
        """Post as the bot through the native helper. Plain text is escaped; step messages are admin HTML."""
        if not body or (not isinstance(body, str)) or is_html_empty(body):
            return self.env['mail.message']
        return channel._chatbot_post_message(self.chatbot_script_id, body)

    def _xammer_post_text(self, channel, text):
        text = (text or '').strip()
        return self._xammer_post(channel, plaintext2html(text)) if text else self.env['mail.message']

    def _xammer_post_pending_reply(self, channel, state):
        """Post the AI reply prepared by an ``xammer_ai`` step in this request, unless an operator joined meanwhile."""
        reply = state.get('reply')
        if not reply:
            return self.env['mail.message']
        turn_id = state.get('turn_id')
        if channel._xammer_human_present():
            if turn_id:
                self.env['xammer.ai.turn']._xammer_finalize(turn_id, {'status': 'skipped_human'})
            return self.env['mail.message']
        message = self._xammer_post_text(channel, reply)
        if turn_id and message:
            self.env['xammer.ai.turn']._xammer_mark_posted_after_commit(turn_id, message.id)
        return message

    def _xammer_route(self, field_name, step_types):
        """Explicit target step, else the first later step of the given types."""
        self.ensure_one()
        target = self[field_name]
        if target:
            return target
        return self.chatbot_script_id.script_step_ids.filtered(
            lambda s: s.sequence > self.sequence and s.step_type in step_types
        ).sorted(lambda s: (s.sequence, s.id))[:1]

    def _xammer_next_by_sequence(self):
        self.ensure_one()
        return self.chatbot_script_id.script_step_ids.filtered(
            lambda s: (s.sequence, s.id) > (self.sequence, self.id)
        ).sorted(lambda s: (s.sequence, s.id))[:1]

    # ------------------------------------------------------------------
    # xammer_ai
    # ------------------------------------------------------------------
    def _xammer_ai_process_answer(self, channel):
        pending = _pending(self.env)
        bot = self.chatbot_script_id.operator_partner_id
        if channel._xammer_human_present():
            pending[channel.id] = {'skip': True}
            return self
        message = channel._xammer_last_visitor_message(bot)
        if not message:
            pending[channel.id] = {'skip': True}
            return self

        profile = self._xammer_profile()
        lead_captured = bool(channel._xammer_lead())
        contact_step = self._xammer_route('xammer_contact_step_id', ('xammer_contact',))
        handover_step = self._xammer_route('xammer_handover_step_id', ('forward_operator', 'create_lead_and_forward'))
        Turn = self.env['xammer.ai.turn']
        token = request_token(self.env)
        turn, created = Turn._xammer_claim(channel.id, message.id, self.id, token)

        if not created and (turn['state'] == 'posted' or turn['request_token'] != token or turn['state'] == 'pending'):
            # Another request owns this visitor message (second tab, client retry) or it was already answered.
            pending[channel.id] = {'skip': True}
            return self

        if created:
            max_calls = self.xammer_max_ai_messages or 15
            if channel._xammer_ai_call_count() >= max_calls:
                Turn._xammer_finalize(turn['id'], {'status': 'limit_reached', 'ai_called': False})
                if not lead_captured and contact_step:
                    pending[channel.id] = {'turn_id': turn['id'], 'reply': profile.limit_text if profile else '',
                                           'contact_reason': 'limit'}
                    return contact_step
                pending[channel.id] = {'turn_id': turn['id'], 'reply': profile.limit_text if profile else ''}
                return self
            turn = self._xammer_run_ai(channel, turn['id'], profile, bot, message, lead_captured)
        # else: retry of the owner request: reuse the finalized result without calling the AI again

        return self._xammer_ai_route(channel, turn, profile, lead_captured, contact_step, handover_step)

    def _xammer_run_ai(self, channel, turn_id, profile, bot, message, lead_captured):
        """Call the AI (no lock held, nothing written in the request transaction yet) and finalize the turn."""
        service, settings = self.env['xammer.ai.config']._make_ai_service()
        history = channel._xammer_history(bot, message)
        knowledge = profile._to_knowledge() if profile else None
        if knowledge is None:
            result = TurnResult(status='config_error', error_message='No knowledge profile configured')
        else:
            result = service.answer(knowledge, history, lead_captured=lead_captured)
        usage = result.usage
        vals = {
            'status': result.status,
            'ai_called': result.status not in ('config_error',) or bool(usage),
            'reply': result.reply or False,
            'answer_available': 'unknown' if result.answer_available is None else ('yes' if result.answer_available else 'no'),
            'needs_follow_up': result.needs_follow_up,
            'wants_contact': result.wants_contact,
            'wants_human': result.wants_human,
            'model': result.model or settings['model'],
            'prompt_tokens': usage.prompt_tokens if usage else 0,
            'output_tokens': usage.output_tokens if usage else 0,
            'total_tokens': usage.total_tokens if usage else 0,
            'estimated_cost': estimate_cost(usage, settings['price_input_per_1m'], settings['price_output_per_1m']),
            'latency_ms': result.latency_ms,
            'error_message': (result.error_message or '')[:500] or False,
        }
        if result.status != 'ok':
            _logger.info('Xammer AI turn failed for channel %s: %s', channel.id, result.status)
        self.env['xammer.ai.turn']._xammer_finalize(turn_id, vals)
        return dict(vals, id=turn_id, state='done', request_token=request_token(self.env))

    def _xammer_ai_route(self, channel, turn, profile, lead_captured, contact_step, handover_step):
        pending = _pending(self.env)
        status = turn.get('status')
        if status == 'limit_reached':
            reply = profile.limit_text if profile else ''
            pending[channel.id] = {'turn_id': turn['id'], 'reply': reply}
            return contact_step if (not lead_captured and contact_step) else self

        if status in FAILURE_STATUSES:
            streak = channel.xammer_ai_failure_streak + 1
            channel.xammer_ai_failure_streak = streak
            reply = profile.fallback_text if profile else ''
            pending[channel.id] = {'turn_id': turn['id'], 'reply': reply}
            wants_person = turn.get('wants_human') or turn.get('wants_contact')
            if streak >= FAILURE_ROUTE_THRESHOLD or wants_person:
                if not lead_captured and contact_step:
                    pending[channel.id]['contact_reason'] = 'failure'
                    return contact_step
                if lead_captured and handover_step and turn.get('wants_human'):
                    return handover_step
            return self

        if channel.xammer_ai_failure_streak:
            channel.xammer_ai_failure_streak = 0
        pending[channel.id] = {'turn_id': turn['id'], 'reply': turn.get('reply') or (profile.fallback_text if profile else '')}
        if turn.get('wants_human'):
            if lead_captured and handover_step:
                return handover_step
            if not lead_captured and contact_step:
                pending[channel.id]['contact_reason'] = 'human'
                return contact_step
        if lead_captured or not contact_step:
            return self
        threshold = self.xammer_contact_after
        if turn.get('wants_contact') or turn.get('needs_follow_up'):
            pending[channel.id]['contact_reason'] = 'contact' if turn.get('wants_contact') else 'unknown'
            return contact_step
        if threshold and channel._xammer_answered_count(exclude_turn_id=turn['id']) + 1 >= threshold:
            pending[channel.id]['contact_reason'] = 'threshold'
            return contact_step
        return self

    # ------------------------------------------------------------------
    # xammer_contact
    # ------------------------------------------------------------------
    def _xammer_contact_process_answer(self, channel):
        pending = _pending(self.env)
        bot = self.chatbot_script_id.operator_partner_id
        if channel._xammer_human_present():
            pending[channel.id] = {'skip': True}
            return self
        message = channel._xammer_last_visitor_message(bot)
        if not message or message.id == channel.xammer_contact_last_message_id:
            # nothing new from the visitor (duplicate trigger): do not ask again
            pending[channel.id] = {'skip': True}
            return self
        channel.xammer_contact_last_message_id = message.id
        values = dict(channel.xammer_contact_values or {})
        stage = channel.xammer_contact_stage if channel.xammer_contact_stage in FIELDS else next_missing(values)
        if not stage:
            return self._xammer_contact_finish(channel)
        profile = self._xammer_profile()
        names = profile._active_service_names() if profile else []
        clean, error = validate(stage, html2plaintext(message.body or ''), names)
        if error:
            pending[channel.id] = {'contact_error': profile._error(stage) if profile else ''}
            return self
        values[stage] = clean
        channel.xammer_contact_values = values
        following = next_missing(values)
        if following:
            channel.xammer_contact_stage = following
            return self
        return self._xammer_contact_finish(channel)

    def _xammer_contact_finish(self, channel):
        channel.xammer_contact_stage = 'done'
        profile = self._xammer_profile()
        next_step = self.xammer_next_step_id or self._xammer_next_by_sequence()
        # The profile's closing text only when the next step does not post its own message (e.g. a "Create Lead"
        # step with "Our team will get in touch soon"), so the visitor never gets two thank-you messages.
        next_has_message = bool(next_step) and not is_html_empty(next_step.message)
        if profile and profile.contact_done_text and not next_has_message:
            _pending(self.env)[channel.id] = {'reply': profile.contact_done_text}
        return next_step or self

    def _xammer_contact_ask(self, channel, state):
        """Post the question for the current stage (with the validation error first, if any)."""
        profile = self._xammer_profile()
        values = dict(channel.xammer_contact_values or {})
        if channel.xammer_contact_stage == 'done' and not next_missing(values):
            return self.env['mail.message']
        posted = self.env['mail.message']
        if channel.xammer_contact_stage not in FIELDS:
            # entering the step
            channel.xammer_contact_stage = next_missing(values) or 'name'
            if not is_html_empty(self.message):
                posted = self._xammer_post(channel, self.message)
        stage = channel.xammer_contact_stage
        lines = []
        if state.get('contact_error'):
            lines.append(state['contact_error'])
        question = profile._question(stage) if profile else stage
        if stage == 'service' and profile:
            names = profile._active_service_names()
            if names:
                question += '\n' + '\n'.join('%d. %s' % (i + 1, n) for i, n in enumerate(names))
        lines.append(question)
        return self._xammer_post_text(channel, '\n'.join(lines)) or posted

    # ------------------------------------------------------------------
    # Contact form (widget): same validation and storage as the typed answers
    # ------------------------------------------------------------------
    def _xammer_form_available(self, channel):
        self.ensure_one()
        return (
            self.step_type == 'xammer_contact'
            and self.xammer_contact_form
            and channel.chatbot_current_step_id == self
            and channel.xammer_contact_stage != 'done'
            and not channel._xammer_human_present()
        )

    def _xammer_form_definition(self, channel):
        """Fields of the contact form, prefilled with the details already given."""
        self.ensure_one()
        profile = self._xammer_profile()
        values = channel.xammer_contact_values or {}
        services = profile._active_service_names() if profile else []
        labels = {
            'name': self.env._('Full name'),
            'email': self.env._('Email'),
            'phone': self.env._('Phone'),
            'company': self.env._('Company'),
            'service': self.env._('Service'),
        }
        input_types = {'name': 'text', 'email': 'email', 'phone': 'tel', 'company': 'text', 'service': 'text'}
        return [{
            'name': name,
            'label': labels[name],
            'type': 'select' if name == 'service' and services else input_types[name],
            'options': services if name == 'service' else [],
            'value': values.get(name) or '',
        } for name in FIELDS]

    def _xammer_form_submit(self, channel, submitted):
        """Validate every field like the typed answers. Store them when all are valid.

        :return: dict of field -> error message (empty when stored)
        """
        self.ensure_one()
        profile = self._xammer_profile()
        names = profile._active_service_names() if profile else []
        values = dict(channel.xammer_contact_values or {})
        errors = {}
        for name in FIELDS:
            raw = submitted.get(name)
            text = raw.strip()[:300] if isinstance(raw, str) else ''
            clean, error = validate(name, text, names)
            if error:
                errors[name] = profile._error(name) if profile else error
            else:
                values[name] = clean
        if errors:
            return errors
        channel.xammer_contact_values = values
        # 'done' + no missing value: the next visitor message (the form summary) finishes the capture.
        channel.xammer_contact_stage = 'done'
        return {}

    # ------------------------------------------------------------------
    # CRM lead (crm_livechat hooks): map captured values, one lead per conversation
    # ------------------------------------------------------------------
    def _chatbot_crm_prepare_lead_values(self, discuss_channel, description):
        vals = super()._chatbot_crm_prepare_lead_values(discuss_channel, description)
        # Source tracking: every lead created by a chatbot script carries the "Website Chatbot"
        # medium (the native source is one record per script, so it cannot tell channels apart).
        medium = self.env.ref('xammer_livechat_ai.utm_medium_website_chatbot', raise_if_not_found=False)
        if medium:
            vals['medium_id'] = medium.id
        # Core leaves chatbot leads without a salesperson. Give them to the team's leader (the
        # "Team Leader" of the sales team set on the step); no leader means it stays unassigned.
        leader = self.env['crm.team'].sudo().browse(vals.get('team_id') or []).user_id
        if leader.active:
            vals['user_id'] = leader.id
        values = discuss_channel.sudo().xammer_contact_values or {}
        if values:
            service = values.get('service') or ''
            company = values.get('company') or ''
            name = ' - '.join(filter(None, [service, company])) or vals.get('name')
            vals.update({
                'name': name[:200],
                'contact_name': values.get('name') or False,
                'partner_name': company or False,
                'email_from': values.get('email') or False,
                'phone': values.get('phone') or False,
                'xammer_required_service': service or False,
                'xammer_capture': True,
                'description': plaintext2html(self.env._('Required service: %s', service)) + vals.get('description', ''),
            })
        return vals

    def _process_step_create_lead(self, discuss_channel):
        channel = discuss_channel.sudo()
        if not channel.xammer_contact_values:
            return super()._process_step_create_lead(discuss_channel)
        # Serialize lead creation per conversation; with REPEATABLE READ a concurrent creator makes this request
        # fail with a serialization error and Odoo retries it, then it finds the lead below.
        self.env.cr.execute('SELECT id FROM discuss_channel WHERE id = %s FOR UPDATE', [channel.id])
        existing = self.env['crm.lead'].sudo().with_context(active_test=False).search(
            [('origin_channel_id', '=', channel.id), ('xammer_capture', '=', True)], limit=1)
        if existing:
            vals = self._chatbot_crm_prepare_lead_values(channel, '')
            update = {k: vals[k] for k in ('contact_name', 'partner_name', 'email_from', 'phone', 'xammer_required_service') if vals.get(k)}
            existing.write(update)
            existing.message_post(body=self.env._('Contact details updated from the live chat conversation.'))
            return existing
        try:
            with self.env.cr.savepoint():
                # sudo channel: lead creation reads the conversation (chatbot_message_ids is restricted to Live Chat
                # managers), and some installed modules read it from the visitor's environment, which is refused.
                return super()._process_step_create_lead(channel)
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise  # let Odoo retry the request
        except UserError as error:
            # Another rule refused the new lead (e.g. an automation rejecting duplicate phone numbers) or an access
            # rule blocked it. Keep the conversation going: attach the enquiry to the matching lead instead of
            # failing the whole request, which would also lose the captured details and the closing message.
            _logger.warning('Xammer chatbot: lead creation refused for channel %s: %s', channel.id, error)
            return self._xammer_attach_to_existing_lead(channel, str(error))
        except Exception as error:  # noqa: BLE001 - any failure of other modules must not break the visitor's chat
            _logger.exception('Xammer chatbot: lead creation failed for channel %s', channel.id)
            return self._xammer_attach_to_existing_lead(channel, repr(error))

    def _xammer_attach_to_existing_lead(self, channel, reason):
        values = channel.xammer_contact_values or {}
        Lead = self.env['crm.lead'].sudo().with_context(active_test=False)
        domain = []
        if values.get('email'):
            domain = [('email_from', '=ilike', values['email'])]
        if values.get('phone'):
            phone_domain = ['|', ('phone', '=', values['phone']), ('phone_sanitized', '=', values['phone'])]
            domain = ['|'] + domain + phone_domain if domain else phone_domain
        lead = Lead.search(domain, order='id desc', limit=1) if domain else Lead
        _logger.info('Xammer chatbot: new lead refused for channel %s (%s); attached to lead %s',
                     channel.id, reason, lead.id or '-')
        if lead:
            lines = [self.env._('New live chat enquiry (conversation #%s).', channel.id)]
            labels = {'name': self.env._('Name'), 'email': self.env._('Email'), 'phone': self.env._('Phone'),
                      'company': self.env._('Company'), 'service': self.env._('Service')}
            lines += ['%s: %s' % (labels[key], values[key]) for key in FIELDS if values.get(key)]
            lead.message_post(body=plaintext2html('\n'.join(lines)), subtype_xmlid='mail.mt_note')
        return lead

    @api.model
    def _xammer_step_types(self):
        return XAMMER_STEP_TYPES
