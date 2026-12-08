# -*- coding: utf-8 -*-
from odoo import api, fields, models

XAMMER_STEP_TYPES = ('xammer_ai', 'xammer_contact')


class ChatbotScript(models.Model):
    _inherit = 'chatbot.script'

    xammer_enabled = fields.Boolean(
        'Uses Xammer AI', compute='_compute_xammer_enabled',
        help='The script contains an AI answer or contact capture step.')

    @api.depends('script_step_ids.step_type')
    def _compute_xammer_enabled(self):
        for script in self:
            script.xammer_enabled = any(s.step_type in XAMMER_STEP_TYPES for s in script.script_step_ids)
