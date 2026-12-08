# -*- coding: utf-8 -*-
from odoo import fields, models


class XammerAiFaq(models.Model):
    _name = 'xammer.ai.faq'
    _description = 'Xammer AI FAQ'
    _order = 'sequence, id'
    _rec_name = 'question'

    profile_id = fields.Many2one('xammer.ai.profile', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='profile_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    question = fields.Char(required=True)
    answer = fields.Text(required=True)
    keywords = fields.Char(help='Comma-separated words that should match this FAQ (synonyms, product names).')
