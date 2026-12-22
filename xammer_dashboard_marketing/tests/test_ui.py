# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged

from .test_tracking import ensure_chatbot_medium

ACTION_URL = '/odoo/action-xammer_dashboard.xammer_dashboard_client_action'


@tagged('post_install', '-at_install')
class TestMarketingDashboardInterface(HttpCase):

    def test_date_filter_changes_the_data(self):
        lead = self.env['crm.lead'].create({'name': 'January 2020 lead', 'type': 'lead',
                                            'medium_id': self.env.ref('utm.utm_medium_website').id})
        self.env.cr.execute("UPDATE crm_lead SET create_date = '2020-01-15 10:00:00' WHERE id = %s", (lead.id,))
        self.env.invalidate_all()
        self.start_tour(ACTION_URL, 'xammer_marketing_dashboard_tour', login='admin')

    def test_lead_tracking_tour(self):
        website = self.env.ref('utm.utm_medium_website')
        chatbot = ensure_chatbot_medium(self.env)
        Lead = self.env['crm.lead']
        Lead.create({'name': 'Tour website lead', 'type': 'opportunity', 'medium_id': website.id,
                     'user_id': False, 'email_from': 'tour.web@example.test'})
        Lead.create({'name': 'Tour chatbot lead', 'type': 'opportunity', 'medium_id': chatbot.id, 'user_id': False})
        for index in range(24):
            Lead.create({'name': 'Tour bulk %02d' % index, 'type': 'opportunity', 'medium_id': website.id,
                         'user_id': False})
        self.start_tour(ACTION_URL, 'xammer_marketing_tracking_tour', login='admin')
