# -*- coding: utf-8 -*-
"""Give the Dashboards app back to Odoo when this addon is removed.

The data file changes records owned by other addons (the app's action, and our own app menu),
which Odoo does not revert on uninstall.
"""


def uninstall_hook(env):
    data = env['ir.model.data']
    root = env.ref('spreadsheet_dashboard.spreadsheet_dashboard_menu_root', raise_if_not_found=False)
    native = env.ref('spreadsheet_dashboard.ir_actions_dashboard_action', raise_if_not_found=False)
    if root and native:
        root.action = '%s,%s' % (native._name, native.id)
    own_root = data._xmlid_to_res_id('xammer_dashboard.menu_xammer_dashboard_root', raise_if_not_found=False)
    if own_root:
        env['ir.ui.menu'].with_context(active_test=False).browse(own_root).active = True
