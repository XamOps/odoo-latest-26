# -*- coding: utf-8 -*-
import pytz

from odoo import api, fields, models

from . import config


class HrJob(models.Model):
    _inherit = 'hr.job'

    xammer_published = fields.Boolean(
        string='Show on Xammer.com', copy=False, tracking=True,
        help="Listed on the xammer.com careers page while the job is active and its application "
             "deadline (if any) is not past. Archive the job, or switch this off, to remove it.")
    xammer_published_date = fields.Date(
        string='Published on Xammer.com', copy=False, readonly=True,
        help="Set the first time the job is shown on xammer.com.")
    xammer_experience = fields.Char(string='Experience', help="Shown on xammer.com, e.g. '2-4 years'.")
    xammer_deadline = fields.Date(
        string='Application Deadline', copy=False,
        help="Last day to apply on xammer.com. The job disappears from the site the day after.")
    xammer_location = fields.Char(
        string='Location on Xammer.com',
        help="Text shown on xammer.com, e.g. 'Delhi / Remote'. Empty: the job location's city "
             "(or 'Remote' when the job has no location).")

    @api.model_create_multi
    def create(self, vals_list):
        today = fields.Date.context_today(self)
        for vals in vals_list:
            if vals.get('xammer_published') and not vals.get('xammer_published_date'):
                vals['xammer_published_date'] = today
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('xammer_published'):
            unpublished = self.filtered(lambda job: not job.xammer_published_date)
            result = super().write(vals)
            unpublished.write({'xammer_published_date': fields.Date.context_today(self)})
            return result
        return super().write(vals)

    # ------------------------------------------------------------------ public visibility
    @api.model
    def _xammer_today(self):
        """Today in the careers time zone (deadlines are calendar days for candidates)."""
        tz = pytz.timezone(config.get(self.env, 'timezone'))
        return fields.Datetime.now().replace(tzinfo=pytz.utc).astimezone(tz).date()

    @api.model
    def _xammer_visible_domain(self):
        """The only rule deciding what xammer.com may show or accept applications for."""
        domain = [
            ('xammer_published', '=', True),
            ('active', '=', True),
            '|', ('xammer_deadline', '=', False), ('xammer_deadline', '>=', self._xammer_today()),
        ]
        company_ids = config.get_ids(self.env, 'company_ids')
        if company_ids:
            domain.append(('company_id', 'in', company_ids))
        return domain

    def _xammer_location_label(self):
        self.ensure_one()
        if self.xammer_location:
            return self.xammer_location.strip()
        if not self.address_id:
            return self.env._("Remote")
        return self.address_id.city or self.address_id.name or ''
