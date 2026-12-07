# -*- coding: utf-8 -*-
from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.crm_dashboard_landing import uninstall_hook

CRM_MENUS = [
    'crm.crm_menu_sales', 'crm.menu_crm_opportunities', 'crm.crm_menu_leads',
    'crm.crm_menu_report', 'crm.crm_menu_config', 'crm_dashboard.crm_dashboard_menu',
]


@tagged('post_install', '-at_install')
class TestCrmDashboardLanding(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root = cls.env.ref('crm.crm_menu_root')
        cls.dashboard_action = cls.env.ref('crm_dashboard.action_crm_lead_all_dashboard')

        def user(login, group):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.link(cls.env.ref(group).id)],
            })
        cls.salesman = user('dash_salesman', 'sales_team.group_sale_salesman')
        cls.other_salesman = user('dash_other', 'sales_team.group_sale_salesman')
        cls.manager = user('dash_manager', 'sales_team.group_sale_manager')

        cls.country_mine = cls.env.ref('base.be')
        cls.country_other = cls.env.ref('base.fr')
        cls.campaign_other = cls.env['utm.campaign'].create({'name': 'Dash campaign (other)'})
        Lead = cls.env['crm.lead']
        cls.mine = Lead.create({
            'name': 'Mine', 'type': 'opportunity', 'user_id': cls.salesman.id,
            'country_id': cls.country_mine.id, 'expected_revenue': 100,
        })
        cls.other = Lead.create({
            'name': 'Other', 'type': 'opportunity', 'user_id': cls.other_salesman.id,
            'country_id': cls.country_other.id, 'expected_revenue': 5000,
            'campaign_id': cls.campaign_other.id,
        })
        cls.other_lost = Lead.create({
            'name': 'Other lost', 'type': 'opportunity', 'user_id': cls.other_salesman.id,
        })
        cls.other_lost.action_set_lost()
        cls.other.activity_schedule('mail.mail_activity_data_todo', user_id=cls.other_salesman.id)

    # -- landing page --------------------------------------------------------------------

    def test_crm_app_opens_standard_landing_page(self):
        pipeline = self.env.ref('crm.action_your_pipeline')
        self.assertEqual(self.root.action, pipeline)
        for user in (self.salesman, self.manager):
            menus = self.env['ir.ui.menu'].with_user(user).load_web_menus(False)
            self.assertEqual(menus[self.root.id]['actionID'], pipeline.id)
            self.assertNotEqual(menus[self.root.id]['actionID'], self.dashboard_action.id)

    def test_dashboard_is_first_crm_menu_and_opens_vendor_dashboard(self):
        dashboard_menu = self.env.ref('crm_dashboard.crm_dashboard_menu')
        self.assertEqual(dashboard_menu.parent_id, self.root)
        self.assertEqual(dashboard_menu.action, self.dashboard_action)
        self.assertEqual(self.dashboard_action.tag, 'crm_dashboard')
        children = self.env['ir.ui.menu'].with_user(self.salesman).search([('parent_id', '=', self.root.id)])
        self.assertEqual(children[0], dashboard_menu)
        menus = self.env['ir.ui.menu'].with_user(self.salesman).load_web_menus(False)
        self.assertIn(dashboard_menu.id, menus[self.root.id]['children'])
        self.assertEqual(menus[dashboard_menu.id]['actionID'], self.dashboard_action.id)
        self.assertEqual(self.env['ir.ui.menu'].search_count(
            [('parent_id', '=', self.root.id), ('name', '=', 'Dashboard')]), 1)

    def test_single_crm_app_and_existing_menus_kept(self):
        apps = self.env['ir.ui.menu'].search([('parent_id', '=', False), ('name', '=', 'CRM')])
        self.assertEqual(apps, self.root)
        visible = self.env['ir.ui.menu'].with_user(self.salesman)._visible_menu_ids()
        for xmlid in CRM_MENUS:
            menu = self.env.ref(xmlid)
            self.assertTrue(menu._get_full_name().startswith('CRM'), xmlid)
            if xmlid == 'crm.crm_menu_leads':
                # standard: shown only when the "Leads" setting (Show Lead Menu group) is enabled
                self.assertEqual(menu.group_ids, self.env.ref('crm.group_use_lead'))
            elif xmlid == 'crm.crm_menu_config':
                # standard: Configuration is for sales managers only; unchanged by this module
                manager_visible = self.env['ir.ui.menu'].with_user(self.manager)._visible_menu_ids()
                self.assertIn(menu.id, manager_visible)
                self.assertNotIn(menu.id, visible)
            else:
                self.assertIn(menu.id, visible, xmlid)
        self.assertEqual(self.env.ref('crm.menu_crm_opportunities').action,
                         self.env.ref('crm.action_your_pipeline'))

    def test_uninstall_hook_restores_default(self):
        uninstall_hook(self.env)
        self.assertFalse(self.root.action)

    # -- record rules respected ------------------------------------------------------------

    def _call(self, user, method, *args):
        return getattr(self.env['crm.lead'].with_user(user), method)(*args)

    def test_country_rankings_respect_record_rules(self):
        names = [row[0] for row in self._call(self.salesman, 'get_top_country_count', 'year')['country_count']]
        self.assertIn(self.country_mine.name, names)
        self.assertNotIn(self.country_other.name, names)
        revenue = self._call(self.salesman, 'get_top_country_revenue', 'year')['country_revenue']
        self.assertNotIn(self.country_other.name, [row[0] for row in revenue])
        manager = [row[0] for row in self._call(self.manager, 'get_top_country_count', 'year')['country_count']]
        self.assertIn(self.country_other.name, manager)

    def test_utm_pies_respect_record_rules(self):
        self.assertNotIn(self.campaign_other.name, self._call(self.salesman, 'get_the_campaign_pie', 'year')[1])
        self.assertIn(self.campaign_other.name, self._call(self.manager, 'get_the_campaign_pie', 'year')[1])
        for method in ('get_the_source_pie', 'get_the_medium_pie'):
            counts, names = self._call(self.manager, method, 'year')
            self.assertEqual(len(counts), len(names))

    def test_activities_and_lost_respect_record_rules(self):
        self.assertEqual(self._call(self.salesman, 'get_crm_activities', 'year'), [[], []])
        counts, names = self._call(self.manager, 'get_crm_activities', 'year')
        self.assertTrue(counts and all(isinstance(n, str) for n in names))
        self.assertEqual(sum(self._call(self.salesman, 'get_total_lost_crm', 'year')['count']), 0)
        lost = self._call(self.manager, 'get_total_lost_crm', 'year')
        self.assertEqual(len(lost['month']), 12)
        self.assertGreaterEqual(sum(lost['count']), 1)

    def test_other_company_leads_excluded(self):
        other_company = self.env['res.company'].create({'name': 'Dash Other Co'})
        self.env['crm.lead'].create({
            'name': 'Other company', 'type': 'opportunity', 'company_id': other_company.id,
            'country_id': self.env.ref('base.de').id, 'user_id': False,
        })
        names = [row[0] for row in self.env['crm.lead'].with_user(self.manager).with_context(
            allowed_company_ids=self.env.company.ids).get_top_country_count('year')['country_count']]
        self.assertNotIn(self.env.ref('base.de').name, names)
