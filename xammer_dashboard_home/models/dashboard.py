# -*- coding: utf-8 -*-
from odoo import api, models
from odoo.exceptions import AccessError

NATIVE_ACTION = 'spreadsheet_dashboard.ir_actions_dashboard_action'


class XammerDashboard(models.Model):
    _inherit = 'xammer.dashboard'

    @api.model
    def get_landing_action(self):
        """Where the Dashboards app icon leads for the current user.

        Routing follows authorization only. The search below runs with the user's own rights, so
        it returns exactly the dashboards their groups authorize (access rights and record rules);
        the first one by sequence wins, and the sidebar lists the others. There is no mapping by
        department, employee or user id: a group must be assigned to a dashboard to open it.

        A user with no authorized Xammer dashboard gets the native Odoo dashboards.
        """
        try:
            dashboard = self.search([], limit=1)
        except AccessError:
            dashboard = self.browse()
        if dashboard:
            return {
                'type': 'ir.actions.client',
                'tag': 'xammer_dashboard.main',
                'name': self.env._("Dashboards"),
                'params': {'dashboard_id': dashboard.id},
            }
        return self.env['ir.actions.actions']._for_xml_id(NATIVE_ACTION)
