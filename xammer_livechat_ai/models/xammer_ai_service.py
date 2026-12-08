# -*- coding: utf-8 -*-
from odoo import fields, models


class XammerAiService(models.Model):
    _name = 'xammer.ai.service'
    _description = 'Xammer AI Service Offered'
    _order = 'sequence, id'

    profile_id = fields.Many2one('xammer.ai.profile', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='profile_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char('Service', required=True)
    description = fields.Text(help='What the service includes. Shared with the assistant as knowledge.')
