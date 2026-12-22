# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged

from .common import DepartmentFixtures

HOME = '/odoo'


@tagged('post_install', '-at_install')
class TestDashboardsIconRouting(DepartmentFixtures, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._make_fixtures()

    def test_marketing_user_opens_marketing(self):
        self.start_tour(HOME, 'xammer_home_marketing_tour', login='home_marketing')

    def test_sales_user_opens_sales(self):
        self.start_tour(HOME, 'xammer_home_sales_tour', login='home_sales')

    def test_user_without_xammer_access_opens_native_dashboards(self):
        self.start_tour(HOME, 'xammer_home_native_tour', login='home_plain')

    def test_administrator_sees_all_dashboards_and_both_entries(self):
        self.start_tour(HOME, 'xammer_home_admin_tour', login='home_admin')
