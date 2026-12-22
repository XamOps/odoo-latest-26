# -*- coding: utf-8 -*-
"""Upgrade to Marketing-only lead reporting.

* Flag the Website and Website Chatbot mediums as Marketing sources (configuration only).
* Section order Overview, Lead Tracking, Lead Pipeline, Website; Website marked Coming soon.
* Rename the widgets whose meaning changed, so names match the new definitions.

Leads are not modified: leads without a Marketing medium simply stop counting in Marketing.
"""
from odoo import SUPERUSER_ID, api

from odoo.addons.xammer_dashboard_marketing.hooks import apply_section_layout, flag_default_marketing_mediums

RENAMES = {
    'marketing_widget_kpi_total': 'Total Marketing Leads',
    'marketing_widget_kpi_new': 'New Marketing Leads',
    'marketing_widget_kpi_qualified': 'Qualified Leads',
    'marketing_widget_kpi_converted': 'Converted Leads',
    'marketing_widget_chart_time': 'Marketing Leads Over Time',
    'marketing_widget_chart_source': 'Marketing Leads by Source',
    'marketing_widget_chart_status': 'Marketing Lead Status',
    'marketing_widget_table_recent': 'Recent Marketing Leads',
    'marketing_widget_tracking_kpi_total': 'Marketing Leads',
    'marketing_widget_tracking_chart_source': 'Leads by Marketing Source',
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    flag_default_marketing_mediums(env)
    apply_section_layout(env)
    for name, label in RENAMES.items():
        widget = env.ref('xammer_dashboard_marketing.%s' % name, raise_if_not_found=False)
        if widget:
            widget.name = label
