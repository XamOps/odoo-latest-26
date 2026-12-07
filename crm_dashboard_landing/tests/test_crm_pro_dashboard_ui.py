# -*- coding: utf-8 -*-
import odoo.tests


@odoo.tests.tagged('post_install', '-at_install')
class TestCrmProDashboardUnit(odoo.tests.HttpCase):
    """Runs only this module's OWL unit tests (Hoot), filtered by name."""

    @odoo.tests.no_retry
    def test_crm_pro_dashboard_js_unit(self):
        self.browser_js(
            '/web/tests?headless&loglevel=2&preset=desktop&timeout=15000&filter=crm_pro_dashboard',
            "", "", login='admin', timeout=1200, success_signal="[HOOT] Test suite succeeded",
        )
