# -*- coding: utf-8 -*-
"""Which CRM leads belong to Marketing, and how new leads get their origin.

Rule (the only one, used by every Marketing widget): a lead is a Marketing lead when its UTM
medium (``crm.lead.medium_id``, the native "Medium" field of the lead form) is flagged as a
Marketing source. Nothing else makes a lead Marketing: not its salesperson, not being unassigned,
not having been created by hand, and not a missing medium.

Origins set when a lead is created:

* Website form: ``website_crm`` sets the medium "Website" (flagged Marketing by default).
* Website chatbot: ``xammer_livechat_ai`` sets the medium "Website Chatbot" (flagged by default).
* Created by hand in the CRM form: the medium defaults to "Manual Entry", which is *not* Marketing.
  Marketing users pick "Marketing Manual Entry" (or Campaign, Referral) when the lead is theirs.
* Anything else (import, email gateway, API) keeps whatever medium it brings, or none, and is then
  not Marketing. Nothing is guessed.
"""
from odoo import api, fields, models

MANUAL_ENTRY_XMLID = 'xammer_dashboard_marketing.utm_medium_manual_entry'
NEW_FORM_CONTEXT = 'xammer_new_lead_form'


class UtmMedium(models.Model):
    _inherit = 'utm.medium'

    xammer_marketing = fields.Boolean(
        string='Marketing Source',
        groups='xammer_dashboard.group_dashboard_admin',
        help="Leads with this medium count as Marketing leads in the Marketing dashboard. "
             "Leads with any other medium, or none, are left out.")


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    def onchange(self, values, field_names, fields_spec):
        # The first onchange of a new record is how the web client asks for default values: only
        # leads created by hand in a form go through it (imports, email gateway, website and
        # chatbot create leads directly).
        if not field_names:
            self = self.with_context(**{NEW_FORM_CONTEXT: True})
        return super().onchange(values, field_names, fields_spec)

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        if (self.env.context.get(NEW_FORM_CONTEXT) and 'medium_id' in fields_list
                and not defaults.get('medium_id')):
            medium = self.env.ref(MANUAL_ENTRY_XMLID, raise_if_not_found=False)
            if medium:
                defaults['medium_id'] = medium.id
        return defaults
