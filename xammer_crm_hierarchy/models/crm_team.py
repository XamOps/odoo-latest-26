# -*- coding: utf-8 -*-
from odoo import fields, models


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    sales_manager_id = fields.Many2one(
        'res.users', string='Sales Manager', domain=[('share', '=', False)],
        index=True, check_company=True,
        help="Manages this team. A Sales Manager can manage several teams. "
             "The Team Leader stays in the standard 'Team Leader' field.")
