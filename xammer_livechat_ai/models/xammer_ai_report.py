# -*- coding: utf-8 -*-
from odoo import fields, models, tools
from odoo.tools import SQL


class XammerAiReport(models.Model):
    """One row per conversation handled by the AI. Built from real turn and lead records (read-only SQL view)."""
    _name = 'xammer.ai.report'
    _description = 'Xammer AI Conversation Report'
    _auto = False
    _order = 'date desc'
    _rec_name = 'channel_id'

    channel_id = fields.Many2one('discuss.channel', 'Conversation', readonly=True)
    livechat_channel_id = fields.Many2one('im_livechat.channel', 'Live Chat Channel', readonly=True)
    date = fields.Datetime('Started', readonly=True)
    turn_count = fields.Integer('Visitor Messages Processed', readonly=True)
    ai_reply_count = fields.Integer('AI Responses', readonly=True)
    unanswered_count = fields.Integer('Unanswered Questions', readonly=True)
    failure_count = fields.Integer('AI Failures', readonly=True)
    limit_count = fields.Integer('Limit Refusals', readonly=True)
    prompt_tokens = fields.Integer('Input Tokens', readonly=True, groups='base.group_system')
    output_tokens = fields.Integer('Output Tokens', readonly=True, groups='base.group_system')
    total_tokens = fields.Integer('Total Tokens', readonly=True, groups='base.group_system')
    estimated_cost = fields.Float('Estimated Cost (USD)', digits=(16, 6), readonly=True, groups='base.group_system')
    has_lead = fields.Boolean('Lead Created', readonly=True)
    handed_over = fields.Boolean('Handled by Operator', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(SQL(
            """
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    t.channel_id AS id,
                    t.channel_id AS channel_id,
                    c.livechat_channel_id AS livechat_channel_id,
                    MIN(t.create_date) AS date,
                    COUNT(*) AS turn_count,
                    COUNT(*) FILTER (WHERE t.status = 'ok') AS ai_reply_count,
                    COUNT(*) FILTER (WHERE t.is_unanswered) AS unanswered_count,
                    COUNT(*) FILTER (WHERE t.is_failure) AS failure_count,
                    COUNT(*) FILTER (WHERE t.status = 'limit_reached') AS limit_count,
                    COALESCE(SUM(t.prompt_tokens), 0) AS prompt_tokens,
                    COALESCE(SUM(t.output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(t.total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(t.estimated_cost), 0) AS estimated_cost,
                    EXISTS (SELECT 1 FROM crm_lead l WHERE l.origin_channel_id = t.channel_id) AS has_lead,
                    EXISTS (
                        SELECT 1 FROM im_livechat_channel_member_history h
                        WHERE h.channel_id = t.channel_id AND h.livechat_member_type = 'agent'
                    ) AS handed_over
                FROM xammer_ai_turn t
                JOIN discuss_channel c ON c.id = t.channel_id
                GROUP BY t.channel_id, c.livechat_channel_id
            )
            """,
            SQL.identifier(self._table),
        ))
