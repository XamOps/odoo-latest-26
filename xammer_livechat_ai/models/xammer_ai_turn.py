# -*- coding: utf-8 -*-
"""AI turn ledger: one row per visitor message answered (or refused) by an ``xammer_ai`` step.

Concurrency design
------------------
Odoo re-runs a whole HTTP request (up to 5 times) after a serialization failure or deadlock. A Gemini call made
inside the request transaction would then be repeated. To prevent that, the turn row is written in its own short
transaction (a separate cursor) *before* the Gemini call and updated (again in its own transaction) right after it:

* claim:    INSERT (channel, visitor message) with a unique constraint -> exactly one owner request
* finalize: store reply, flags, usage, cost
* posted:   after the main transaction commits (postcommit), store the posted reply message

A retry of the owner request (same request token) finds the finalized row and reuses the reply without calling
Gemini. Another request for the same visitor message (second tab, client retry) is not the owner and never posts.
No row lock is held while Gemini is called: the separate transactions commit immediately and the main transaction
has not written anything yet at that point.
"""
import logging
import uuid

import psycopg2

from odoo import api, fields, models
from odoo.http import request

_logger = logging.getLogger(__name__)

STATUSES = [
    ('ok', 'Answered'),
    ('limit_reached', 'Message Limit Reached'),
    ('timeout', 'Timeout'),
    ('rate_limited', 'Rate Limited'),
    ('provider_error', 'Provider Error'),
    ('network_error', 'Network Error'),
    ('config_error', 'Configuration Error'),
    ('empty', 'Empty Answer'),
    ('invalid_response', 'Invalid Answer'),
    ('skipped_human', 'Skipped (operator joined)'),
]
FAILURE_STATUSES = ('timeout', 'rate_limited', 'provider_error', 'network_error', 'config_error', 'empty', 'invalid_response')

#: Fields copied between transactions as plain values.
SNAPSHOT_FIELDS = (
    'id', 'request_token', 'state', 'status', 'reply', 'answer_available', 'needs_follow_up', 'wants_contact',
    'wants_human', 'ai_called',
)


def request_token(env):
    """Identifies the HTTP request across Odoo's automatic retries (same request object, same environ)."""
    if env.context.get('xammer_request_token'):
        return env.context['xammer_request_token']
    if request:
        environ = request.httprequest.environ
        return environ.setdefault('xammer_livechat_ai.request_token', uuid.uuid4().hex)
    return uuid.uuid4().hex


class XammerAiTurn(models.Model):
    _name = 'xammer.ai.turn'
    _description = 'Xammer AI Turn'
    _order = 'id desc'
    _rec_name = 'channel_id'

    channel_id = fields.Many2one('discuss.channel', 'Conversation', required=True, ondelete='cascade', index=True, readonly=True)
    livechat_channel_id = fields.Many2one(related='channel_id.livechat_channel_id', store=True, string='Live Chat Channel')
    user_message_id = fields.Many2one('mail.message', 'Visitor Message', ondelete='set null', readonly=True)
    reply_message_id = fields.Many2one('mail.message', 'Posted Reply', ondelete='set null', readonly=True)
    script_step_id = fields.Many2one('chatbot.script.step', 'Step', ondelete='set null', readonly=True)
    request_token = fields.Char(readonly=True, groups='base.group_system', copy=False)
    state = fields.Selection([('pending', 'Pending'), ('done', 'Done'), ('posted', 'Posted')],
                             default='pending', required=True, readonly=True, index=True)
    status = fields.Selection(STATUSES, readonly=True, index=True)
    is_failure = fields.Boolean(compute='_compute_is_failure', store=True, string='AI Failure')
    ai_called = fields.Boolean('AI Called', readonly=True)
    reply = fields.Text('AI Reply', readonly=True)
    answer_available = fields.Selection([('yes', 'Yes'), ('no', 'No'), ('unknown', 'Unknown')],
                                        string='Answered from Knowledge', readonly=True)
    is_unanswered = fields.Boolean(compute='_compute_is_failure', store=True, string='Unanswered Question')
    needs_follow_up = fields.Boolean(readonly=True)
    wants_contact = fields.Boolean('Contact Requested', readonly=True)
    wants_human = fields.Boolean('Human Requested', readonly=True)
    model = fields.Char('AI Model', readonly=True)
    prompt_tokens = fields.Integer(readonly=True, groups='base.group_system')
    output_tokens = fields.Integer(readonly=True, groups='base.group_system')
    total_tokens = fields.Integer(readonly=True, groups='base.group_system')
    estimated_cost = fields.Float('Estimated Cost (USD)', digits=(16, 6), readonly=True, groups='base.group_system')
    latency_ms = fields.Integer('Latency (ms)', readonly=True)
    error_message = fields.Char('Error', readonly=True)

    _channel_message_uniq = models.Constraint(
        'UNIQUE(channel_id, user_message_id)', 'A visitor message can only be answered once.')

    @api.depends('status', 'answer_available')
    def _compute_is_failure(self):
        for turn in self:
            turn.is_failure = turn.status in FAILURE_STATUSES
            turn.is_unanswered = turn.status == 'ok' and turn.answer_available == 'no'

    # ------------------------------------------------------------------
    # Separate-transaction helpers (never called with a user-facing env)
    # ------------------------------------------------------------------
    @api.model
    def _xammer_snapshot(self, turn):
        snapshot = {f: turn[f] for f in SNAPSHOT_FIELDS if f != 'id'}
        snapshot['id'] = turn.id
        return snapshot

    @api.model
    def _xammer_claim(self, channel_id, message_id, step_id, token):
        """Return (snapshot, created). ``created`` is True only for the request that inserted the row."""
        domain = [('channel_id', '=', channel_id), ('user_message_id', '=', message_id)]
        with self.env.registry.cursor() as cr:
            Turn = self.env(cr=cr, su=True)['xammer.ai.turn']
            existing = Turn.search(domain, limit=1)
            if existing:
                return self._xammer_snapshot(existing), False
            try:
                with cr.savepoint():
                    turn = Turn.create({
                        'channel_id': channel_id,
                        'user_message_id': message_id,
                        'script_step_id': step_id,
                        'request_token': token,
                        'state': 'pending',
                    })
                    turn.flush_recordset()
            except psycopg2.IntegrityError:
                # concurrent insert won the race
                Turn.env.invalidate_all()
                return self._xammer_snapshot(Turn.search(domain, limit=1)), False
            return self._xammer_snapshot(turn), True

    @api.model
    def _xammer_finalize(self, turn_id, vals):
        with self.env.registry.cursor() as cr:
            self.env(cr=cr, su=True)['xammer.ai.turn'].browse(turn_id).write(dict(vals, state='done'))

    @api.model
    def _xammer_record(self, channel_id, step_id, vals):
        """Log a turn that made no AI call and has no idempotency key (e.g. skipped)."""
        with self.env.registry.cursor() as cr:
            self.env(cr=cr, su=True)['xammer.ai.turn'].create(dict(
                vals, channel_id=channel_id, script_step_id=step_id, state='done'))

    @api.model
    def _xammer_mark_posted_after_commit(self, turn_id, message_id):
        """Link the posted reply once the request transaction has committed (the message only exists then)."""
        registry = self.env.registry

        def _mark():
            try:
                with registry.cursor() as cr:
                    cr.execute(
                        "UPDATE xammer_ai_turn SET reply_message_id = %s, state = 'posted', write_date = (now() at time zone 'UTC') "
                        "WHERE id = %s",
                        (message_id, turn_id),
                    )
            except Exception:
                _logger.exception('Xammer AI: could not mark turn %s as posted', turn_id)

        self.env.cr.postcommit.add(_mark)
