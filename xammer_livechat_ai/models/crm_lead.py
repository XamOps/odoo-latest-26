# -*- coding: utf-8 -*-
from odoo import fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    xammer_required_service = fields.Char('Required Service', tracking=True)
    xammer_capture = fields.Boolean(
        'Captured by Xammer AI', readonly=True, copy=False,
        help='Set on the single lead created by the AI chatbot contact capture of a conversation.')

    # One AI-captured lead per conversation. Leads created manually from the same chat (native /lead command)
    # are not affected because they do not set xammer_capture.
    _xammer_capture_channel_uniq = models.UniqueIndex(
        '(origin_channel_id) WHERE xammer_capture IS TRUE AND origin_channel_id IS NOT NULL',
        'A conversation can only have one AI-captured lead.',
    )
