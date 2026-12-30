# -*- coding: utf-8 -*-
from odoo import api, models


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    def _xammer_audit_activities(self, label):
        """Log scheduling / completion of activities that belong to a lead."""
        if self.env.context.get('xammer_deleting_lead'):
            return
        Lead = self.env['crm.lead']
        for activity in self.filtered(lambda a: a.res_model == 'crm.lead' and a.res_id):
            lead = Lead.sudo().browse(activity.res_id).exists()
            if not lead:
                continue
            details = '%s: %s (due %s, for %s)' % (
                activity.activity_type_id.name or '', activity.summary or activity.note and 'note' or '',
                activity.date_deadline, activity.user_id.name or '')
            Lead._xammer_audit_log([{
                'lead': lead, 'operation': 'activity', 'field_name': label,
                'previous_value': details if label != 'Activity scheduled' else '',
                'new_value': details if label == 'Activity scheduled' else '',
            }])

    @api.model_create_multi
    def create(self, vals_list):
        activities = super().create(vals_list)
        activities._xammer_audit_activities('Activity scheduled')
        return activities

    def unlink(self):
        self._xammer_audit_activities('Activity completed or removed')
        return super().unlink()
