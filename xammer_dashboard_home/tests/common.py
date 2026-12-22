# -*- coding: utf-8 -*-
from odoo import Command

NATIVE_TAG = 'action_spreadsheet_dashboard'


class DepartmentFixtures:
    """Two department dashboards, each authorized for its own group, plus users around them.

    Names are only labels: routing depends on groups assigned to dashboards, never on names.
    """

    @classmethod
    def _make_fixtures(cls):
        env = cls.env
        Groups, Dashboard, Users = env['res.groups'], env['xammer.dashboard'], env['res.users']
        cls.group_marketing = Groups.create({'name': 'Home test marketing'})
        cls.group_sales = Groups.create({'name': 'Home test sales'})
        # Marketing comes first by sequence, Sales second.
        cls.dash_marketing = Dashboard.create({
            'name': 'Marketing', 'sequence': 10, 'category': 'Marketing',
            'group_ids': [Command.set(cls.group_marketing.ids)]})
        cls.dash_sales = Dashboard.create({
            'name': 'Sales', 'sequence': 20, 'category': 'Sales',
            'group_ids': [Command.set(cls.group_sales.ids)]})
        for dashboard in (cls.dash_marketing, cls.dash_sales):
            env['xammer.dashboard.section'].create({'name': 'Overview', 'dashboard_id': dashboard.id})
        cls.dash_nogroup = Dashboard.create({'name': 'Unassigned dashboard', 'sequence': 1})
        user_group = env.ref('xammer_dashboard.group_dashboard_user')

        def make_user(login, *groups):
            return Users.with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'password': login, 'email': '%s@example.test' % login,
                'group_ids': [Command.set([g.id for g in groups])]})

        base = env.ref('base.group_user')
        cls.marketing_user = make_user('home_marketing', user_group, cls.group_marketing)
        cls.sales_user = make_user('home_sales', user_group, cls.group_sales)
        cls.both_user = make_user('home_both', user_group, cls.group_marketing, cls.group_sales)
        cls.admin_user = make_user('home_admin', env.ref('xammer_dashboard.group_dashboard_admin'))
        cls.dashboard_user_nothing = make_user('home_empty', user_group)
        cls.plain_user = make_user('home_plain', base)  # internal user, no Xammer group at all
