# -*- coding: utf-8 -*-
from odoo import Command
from odoo.tests import HttpCase, no_retry, tagged

ACTION_URL = '/odoo/action-xammer_dashboard.xammer_dashboard_client_action'


@tagged('post_install', '-at_install')
class TestXammerDashboardUI(HttpCase):

    @no_retry
    def test_js_unit(self):
        """Hoot unit tests of this module (filtered by name)."""
        self.browser_js(
            '/web/tests?headless&loglevel=2&preset=desktop&timeout=15000&filter=xammer_dashboard',
            "", "", login='admin', timeout=1200, success_signal="[HOOT] Test suite succeeded",
        )

    def test_dashboard_tour(self):
        self.start_tour(ACTION_URL, 'xammer_dashboard_tour', login='admin')

    def test_empty_state_tour(self):
        self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'XD empty', 'login': 'xd_empty', 'password': 'xd_empty',
            'group_ids': [Command.set([self.env.ref('xammer_dashboard.group_dashboard_user').id])],
        })
        # The sample dashboard is authorized for every Dashboard User: remove it for this check.
        self.env.ref('xammer_dashboard.sample_dashboard').group_ids = [Command.clear()]
        self.start_tour(ACTION_URL, 'xammer_dashboard_empty_tour', login='xd_empty')
