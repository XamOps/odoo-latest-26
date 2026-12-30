# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .notification import PRIORITIES, PRIORITY_RANK, is_within, user_now_hours

PREF_FIELDS = [
    'xammer_notify_desktop', 'xammer_notify_push', 'xammer_notify_sound', 'xammer_min_priority',
    'xammer_dnd', 'xammer_quiet_hours', 'xammer_quiet_start', 'xammer_quiet_end',
    'xammer_working_hours_only', 'xammer_work_start', 'xammer_work_end', 'xammer_work_weekdays_only',
    'xammer_cat_crm', 'xammer_cat_sales', 'xammer_cat_activity', 'xammer_cat_mention',
    'xammer_cat_calendar', 'xammer_cat_admin',
]


class ResUsers(models.Model):
    _inherit = 'res.users'

    xammer_notify_desktop = fields.Boolean('Desktop notifications', default=True,
                                           help="Show notifications on the desktop when Odoo is not in focus.")
    xammer_notify_push = fields.Boolean('Notifications when Odoo is closed (Web Push)', default=True)
    xammer_notify_sound = fields.Boolean('Notification sound', default=True)
    xammer_min_priority = fields.Selection(PRIORITIES, string='Minimum priority', default='normal',
                                           help="Empty means Normal.")
    xammer_dnd = fields.Boolean('Do Not Disturb', compute='_compute_xammer_dnd', inverse='_inverse_xammer_dnd',
                                help="Same as setting your status to 'Do Not Disturb' in Discuss. "
                                     "Notifications are still kept in the bell, without popup, sound or push.")
    xammer_quiet_hours = fields.Boolean('Quiet hours')
    xammer_quiet_start = fields.Float('Quiet from', default=20.0)
    xammer_quiet_end = fields.Float('Quiet until', default=8.0)
    xammer_working_hours_only = fields.Boolean('Alert during working hours only')
    xammer_work_start = fields.Float('Working hours from', default=9.0)
    xammer_work_end = fields.Float('Working hours until', default=18.0)
    xammer_work_weekdays_only = fields.Boolean('Monday to Friday only', default=True)
    xammer_cat_crm = fields.Boolean('CRM', default=True)
    xammer_cat_sales = fields.Boolean('Sales', default=True)
    xammer_cat_activity = fields.Boolean('Activities', default=True)
    xammer_cat_mention = fields.Boolean('Mentions and messages', default=True)
    xammer_cat_calendar = fields.Boolean('Calendar', default=True)
    xammer_cat_admin = fields.Boolean('Administration', default=True)

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + PREF_FIELDS

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + PREF_FIELDS

    @api.depends('manual_im_status')
    def _compute_xammer_dnd(self):
        for user in self:
            user.xammer_dnd = user.manual_im_status == 'busy'

    def _inverse_xammer_dnd(self):
        for user in self:
            if user.xammer_dnd:
                user.manual_im_status = 'busy'
            elif user.manual_im_status == 'busy':
                user.manual_im_status = False

    # ------------------------------------------------------------------
    def _xammer_wants(self, category, priority):
        self.ensure_one()
        field = 'xammer_cat_%s' % category
        if field in self._fields and not self[field]:
            return False
        return PRIORITY_RANK[priority] >= PRIORITY_RANK[self.xammer_min_priority or 'normal']

    def _xammer_is_quiet(self, priority):
        """No popup, sound or push now? (The notification is still stored in the bell.)"""
        self.ensure_one()
        if self.manual_im_status == 'busy':
            return True
        if priority == 'urgent':
            return False  # urgent notifications break through quiet hours, not Do Not Disturb
        hours, weekday = user_now_hours(self)
        if self.xammer_quiet_hours and is_within(hours, self.xammer_quiet_start, self.xammer_quiet_end):
            return True
        if self.xammer_working_hours_only:
            if self.xammer_work_weekdays_only and weekday >= 5:
                return True
            if not is_within(hours, self.xammer_work_start, self.xammer_work_end):
                return True
        return False

    def _xammer_client_prefs(self):
        self.ensure_one()
        return {
            'desktop': self.xammer_notify_desktop,
            'push': self.xammer_notify_push,
            'sound': self.xammer_notify_sound,
        }
