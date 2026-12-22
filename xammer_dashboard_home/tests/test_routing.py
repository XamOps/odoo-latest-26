# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..hooks import uninstall_hook
from .common import NATIVE_TAG, DepartmentFixtures

ROOT = 'spreadsheet_dashboard.spreadsheet_dashboard_menu_root'


@tagged('post_install', '-at_install')
class TestDashboardRouting(DepartmentFixtures, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._make_fixtures()

    def _landing(self, user):
        return self.env['xammer.dashboard'].with_user(user).get_landing_action()

    def _lands_on(self, user, dashboard):
        action = self._landing(user)
        self.assertEqual(action['tag'], 'xammer_dashboard.main', user.login)
        self.assertEqual(action['params']['dashboard_id'], dashboard.id, user.login)

    def _lands_on_native(self, user):
        self.assertEqual(self._landing(user)['tag'], NATIVE_TAG, user.login)

    # ------------------------------------------------------------------ routing
    def test_department_users_land_on_their_dashboard(self):
        self._lands_on(self.marketing_user, self.dash_marketing)
        self._lands_on(self.sales_user, self.dash_sales)

    def test_users_without_an_authorized_dashboard_get_the_native_dashboards(self):
        self._lands_on_native(self.plain_user)
        self._lands_on_native(self.dashboard_user_nothing)

    def test_user_of_several_departments_gets_the_first_by_sequence(self):
        self._lands_on(self.both_user, self.dash_marketing)
        self.dash_sales.sequence = 1
        self._lands_on(self.both_user, self.dash_sales)

    def test_administrator_sees_every_dashboard(self):
        action = self._landing(self.admin_user)
        self.assertEqual(action['tag'], 'xammer_dashboard.main')
        navigation = {d['id'] for d in self.env['xammer.dashboard'].with_user(self.admin_user).get_navigation()}
        self.assertLessEqual({self.dash_marketing.id, self.dash_sales.id, self.dash_nogroup.id}, navigation)

    def test_membership_without_a_group_on_the_dashboard_grants_nothing(self):
        """A dashboard with no authorized group is for administrators only, whoever the user is."""
        self.assertNotEqual(self._landing(self.marketing_user)['params']['dashboard_id'], self.dash_nogroup.id)
        self.assertNotIn(self.dash_nogroup.id,
                         {d['id'] for d in self.env['xammer.dashboard'].with_user(self.sales_user).get_navigation()})

    def test_group_change_changes_the_destination(self):
        self.marketing_user.group_ids = [(4, self.group_sales.id), (3, self.group_marketing.id)]
        self._lands_on(self.marketing_user, self.dash_sales)

    # ------------------------------------------------------------------ authorization on the server
    def test_no_access_to_another_departments_dashboard(self):
        Section = self.env['xammer.dashboard.section']
        sales_section = self.dash_sales.section_ids
        marketing_section = self.dash_marketing.section_ids
        with self.assertRaises(AccessError):
            Section.with_user(self.marketing_user).get_section_data(sales_section.id)
        with self.assertRaises(AccessError):
            Section.with_user(self.sales_user).get_section_data(marketing_section.id)
        with self.assertRaises(AccessError):
            self.dash_sales.with_user(self.marketing_user).read(['name'])
        for user, other in ((self.marketing_user, self.dash_sales), (self.sales_user, self.dash_marketing)):
            self.assertNotIn(other.id, {d['id'] for d in
                                        self.env['xammer.dashboard'].with_user(user).get_navigation()})

    def test_a_forged_dashboard_id_changes_nothing_on_the_server(self):
        """The routing parameter is only a preference of the browser: the data calls decide."""
        Section = self.env['xammer.dashboard.section'].with_user(self.marketing_user)
        with self.assertRaises(AccessError):
            Section.get_section_data(self.dash_sales.section_ids.id)
        navigation = self.env['xammer.dashboard'].with_user(self.marketing_user).get_navigation()
        self.assertEqual([d['id'] for d in navigation], [self.dash_marketing.id])

    # ------------------------------------------------------------------ the routing action
    def test_routing_action_and_rpc_are_open_to_every_internal_user(self):
        """The icon must work for anyone who can open the Dashboards app, including users with no
        Xammer right at all. The routing call itself grants nothing."""
        action = self.env.ref('xammer_dashboard_home.action_dashboards_landing')
        self.assertEqual(action.tag, 'xammer_dashboard_home.landing')
        for user in (self.marketing_user, self.sales_user, self.plain_user, self.admin_user):
            self.assertTrue(self._landing(user)['type'] == 'ir.actions.client', user.login)

    # ------------------------------------------------------------------ menus
    def test_existing_app_is_the_entry_point_and_no_second_icon_exists(self):
        root = self.env.ref(ROOT)
        self.assertEqual(root.action, self.env.ref('xammer_dashboard_home.action_dashboards_landing'))
        for user in (self.marketing_user, self.admin_user, self.plain_user):
            roots = self.env['ir.ui.menu'].with_user(user).get_user_roots()
            self.assertEqual(roots.filtered(lambda m: m.name == 'Dashboards').ids, [root.id], user.login)
        own_root = self.env.ref('xammer_dashboard.menu_xammer_dashboard_root')
        self.assertFalse(own_root.active, "The framework's own app menu is hidden")

    def test_native_dashboards_stay_reachable(self):
        native_menu = self.env.ref('spreadsheet_dashboard.spreadsheet_dashboard_menu_dashboard')
        native_action = self.env.ref('spreadsheet_dashboard.ir_actions_dashboard_action')
        self.assertEqual(native_menu.parent_id, self.env.ref(ROOT))
        self.assertEqual(native_menu.action, native_action)
        self.assertEqual(native_action.tag, NATIVE_TAG)
        for user in (self.marketing_user, self.plain_user, self.admin_user):
            visible = self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()
            self.assertIn(native_menu.id, visible, user.login)

    def test_department_menu_is_for_dashboard_users_only(self):
        menu = self.env.ref('xammer_dashboard_home.menu_department_dashboards')
        self.assertEqual(menu.parent_id, self.env.ref(ROOT))
        Menu = self.env['ir.ui.menu']
        self.assertIn(menu.id, Menu.with_user(self.marketing_user)._visible_menu_ids())
        self.assertNotIn(menu.id, Menu.with_user(self.plain_user)._visible_menu_ids())

    def test_configuration_menus_are_for_administrators_only(self):
        ids = [self.env.ref('xammer_dashboard_home.menu_xammer_config_%s' % name).id
               for name in ('dashboards', 'sections', 'widgets')]
        Menu = self.env['ir.ui.menu']
        self.assertTrue(set(ids) <= set(Menu.with_user(self.admin_user)._visible_menu_ids()))
        self.assertFalse(set(ids) & set(Menu.with_user(self.marketing_user)._visible_menu_ids()))

    # ------------------------------------------------------------------ uninstall
    def test_uninstall_hook_gives_the_app_back_to_odoo(self):
        uninstall_hook(self.env)
        root = self.env.ref(ROOT)
        self.assertEqual(root.action, self.env.ref('spreadsheet_dashboard.ir_actions_dashboard_action'))
        self.assertTrue(self.env.ref('xammer_dashboard.menu_xammer_dashboard_root').active)
