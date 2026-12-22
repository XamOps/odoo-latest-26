# -*- coding: utf-8 -*-
from odoo import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestAccessErrorDialog(HttpCase):

    def test_regular_user_gets_generic_message(self):
        self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'AE user', 'login': 'ae_user', 'password': 'ae_user',
            'group_ids': [Command.set([self.env.ref('base.group_user').id])],
        })
        # Internal users have no access to system parameters: a direct URL raises an AccessError.
        self.start_tour('/odoo/ir.config_parameter/1', 'xammer_access_error_tour', login='ae_user')
