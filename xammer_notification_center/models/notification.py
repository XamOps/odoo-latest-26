# -*- coding: utf-8 -*-
import json
import logging
from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)

CATEGORIES = [
    ('crm', 'CRM'),
    ('sales', 'Sales'),
    ('activity', 'Activities'),
    ('mention', 'Mentions and messages'),
    ('calendar', 'Calendar'),
    ('admin', 'Administration'),
    ('system', 'System'),
]
PRIORITIES = [('normal', 'Normal'), ('important', 'Important'), ('urgent', 'Urgent')]
PRIORITY_RANK = {'normal': 0, 'important': 1, 'urgent': 2}
CATEGORY_ICON = {
    'crm': 'fa-handshake-o', 'sales': 'fa-shopping-cart', 'activity': 'fa-clock-o',
    'mention': 'fa-at', 'calendar': 'fa-calendar', 'admin': 'fa-shield', 'system': 'fa-bell',
}
# Fields a recipient may change on their own notifications
USER_WRITABLE = {'is_read', 'read_date'}


class XammerNotification(models.Model):
    _name = 'xammer.notification'
    _description = 'Notification'
    _order = 'create_date desc, id desc'
    _rec_name = 'title'

    user_id = fields.Many2one('res.users', string='Recipient', required=True, index=True, ondelete='cascade')
    sender_id = fields.Many2one('res.users', string='Sender', ondelete='set null')
    event_type = fields.Char(required=True, index=True, help="Technical event code, e.g. crm.lead_assigned.")
    category = fields.Selection(CATEGORIES, required=True, default='system', index=True)
    title = fields.Char(required=True)
    message = fields.Text()
    res_model = fields.Char(string='Related Model', index=True)
    res_id = fields.Many2oneReference(string='Related Record', model_field='res_model')
    priority = fields.Selection(PRIORITIES, default='normal', required=True)
    is_read = fields.Boolean(default=False, index=True)
    read_date = fields.Datetime()
    delivery_state = fields.Selection([
        ('delivered', 'Delivered in app'),
        ('pushed', 'Delivered in app and pushed'),
        ('quiet', 'In app only (quiet hours, working hours or Do Not Disturb)'),
    ], default='delivered', readonly=True)
    event_key = fields.Char(index=True, readonly=True, help="Prevents duplicate notifications for one event.")
    action_url = fields.Char(compute='_compute_action_url')

    _event_key_uniq = models.UniqueIndex('(user_id, event_key) WHERE event_key IS NOT NULL')

    @api.depends('res_model', 'res_id')
    def _compute_action_url(self):
        for notif in self:
            notif.action_url = ('/mail/view?model=%s&res_id=%s' % (notif.res_model, notif.res_id)
                                if notif.res_model and notif.res_id else False)

    # ------------------------------------------------------------------
    # Recipients may only mark their own notifications as read
    # ------------------------------------------------------------------
    def write(self, vals):
        if not self.env.su and set(vals) - USER_WRITABLE:
            raise AccessError(_("Notifications cannot be modified."))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("Notifications are created by the system only."))
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Client API (used by the systray bell)
    # ------------------------------------------------------------------
    def _client_data(self):
        return [{
            'id': n.id,
            'title': n.title,
            'message': n.message or '',
            'category': n.category,
            'icon': CATEGORY_ICON.get(n.category, 'fa-bell'),
            'priority': n.priority,
            'is_read': n.is_read,
            'res_model': n.res_model,
            'res_id': n.res_id,
            'sender': n.sender_id.name or '',
            'date': fields.Datetime.to_string(n.create_date),
        } for n in self]

    @api.model
    def xammer_systray_data(self, limit=15):
        domain = [('user_id', '=', self.env.uid)]
        user = self.env.user
        return {
            'notifications': self.search(domain, limit=limit)._client_data(),
            'unread': self.search_count(domain + [('is_read', '=', False)]),
            'prefs': user._xammer_client_prefs(),
        }

    @api.model
    def xammer_send_test(self):
        """Send the current user a test notification (checks popup, sound, desktop and push)."""
        self._xammer_notify(self.env.user, 'system.test', _("Test notification"),
                            _("Notifications are working on this device."),
                            sender=self.env['res.users'], priority='important', category='system')
        return True

    def action_mark_read(self):
        self.filtered(lambda n: not n.is_read).write({'is_read': True, 'read_date': fields.Datetime.now()})
        return True

    @api.model
    def action_mark_all_read(self):
        self.search([('user_id', '=', self.env.uid), ('is_read', '=', False)]).action_mark_read()
        return True

    def action_clear(self):
        # sudo: recipients cannot delete; the record rule already limited `self` to their own
        self.check_access('write')
        self.sudo().unlink()
        return True

    def action_open(self):
        self.ensure_one()
        self.action_mark_read()
        if not self.action_url:
            return False
        return {'type': 'ir.actions.act_url', 'url': self.action_url, 'target': 'self'}

    # ------------------------------------------------------------------
    # Engine
    # ------------------------------------------------------------------
    @api.model
    def _xammer_notify(self, users, event_type, title, message='', record=None, sender=None,
                       priority='normal', category='system', event_key=None):
        """Single entry point for every notification.

        Filters recipients (active internal users, not the sender, preference, read access to the
        related record), prevents duplicates, stores the notification, sends it in real time on the
        recipient's own bus channel and queues a Web Push unless quiet hours / Do Not Disturb apply.
        Returns the created notifications.
        """
        sender = sender if sender is not None else self.env.user
        users = users.filtered(lambda u: u.active and not u.share and u != sender)
        if not users:
            return self.browse()
        if record is not None and record:
            record = record[:1]
        message = html2plaintext(message or '').strip()[:500]
        Notif = self.sudo()
        created = Notif.browse()
        for user in users:
            prefs = user.sudo()
            if not prefs._xammer_wants(category, priority):
                continue
            if record and not self._xammer_can_read(user, record):
                continue  # never tell someone about a record they may not open (CRM hierarchy, ...)
            if event_key and Notif.search_count([('user_id', '=', user.id), ('event_key', '=', event_key)]):
                continue
            quiet = prefs._xammer_is_quiet(priority)
            notif = Notif.create({
                'user_id': user.id,
                'sender_id': sender.id if sender and sender.id else False,
                'event_type': event_type,
                'category': category,
                'title': title,
                'message': message,
                'res_model': record._name if record else False,
                'res_id': record.id if record else False,
                'priority': priority,
                'event_key': event_key,
                'delivery_state': 'quiet' if quiet else 'delivered',
            })
            payload = notif._client_data()[0]
            payload['quiet'] = quiet
            user._bus_send('xammer.notification/new', payload)
            if not quiet and prefs.xammer_notify_push and prefs.xammer_notify_desktop:
                if notif._xammer_queue_push():
                    notif.delivery_state = 'pushed'
            created |= notif
        return created

    @api.model
    def _xammer_can_read(self, user, record):
        try:
            record.with_user(user).check_access('read')
            return True
        except AccessError:
            return False

    def _xammer_queue_push(self):
        """Queue a Web Push through Odoo's own infrastructure (mail.push.device / mail.push).

        Queued rows are sent by the mail cron after the transaction commits, so a rolled-back
        event never reaches a phone or desktop.
        """
        self.ensure_one()
        MailThread = self.env['mail.thread']
        devices, private_key, public_key = MailThread._web_push_get_partners_parameters(self.user_id.partner_id.ids)
        if not devices:
            return False
        icon = ('/web/image/res.partner/%d/avatar_128' % self.sender_id.partner_id.id
                if self.sender_id else '/web/static/img/odoo-icon-192x192.png')
        payload = MailThread._web_push_truncate_payload({
            'title': self.title,
            'options': {
                'body': self.message or '',
                'icon': icon,
                'tag': 'xammer-notification-%d' % self.id,
                'requireInteraction': self.priority == 'urgent',
                'data': {'model': self.res_model or '', 'res_id': self.res_id or 0,
                         'xammer_notification_id': self.id},
            },
        })
        self.env['mail.push'].sudo().create([{
            'mail_push_device_id': device.id, 'payload': json.dumps(payload)} for device in devices])
        self.env.ref('mail.ir_cron_web_push_notification')._trigger()
        return True

    # ------------------------------------------------------------------
    # Scheduled jobs
    # ------------------------------------------------------------------
    @api.model
    def _cron_activity_deadlines(self):
        """Activities due today and overdue: one notification per activity and state."""
        today = fields.Date.context_today(self)
        Activity = self.env['mail.activity'].sudo()
        for activity in Activity.search([('date_deadline', '<=', today), ('user_id', '!=', False),
                                         ('active', '=', True)], limit=2000):
            record = self.env[activity.res_model].browse(activity.res_id).exists() if activity.res_model else None
            overdue = activity.date_deadline < today
            what = activity.summary or activity.activity_type_id.name or _("Activity")
            self._xammer_notify(
                activity.user_id,
                'activity.overdue' if overdue else 'activity.due',
                (_("Overdue: %s") if overdue else _("Due today: %s")) % what,
                record.display_name if record else activity.res_name,
                record=record, sender=self.env['res.users'],
                priority='important' if overdue else 'normal', category='activity',
                event_key='activity-%s-%d' % ('overdue' if overdue else 'due', activity.id))

    @api.model
    def _cron_cleanup(self, days=90):
        limit = fields.Datetime.now() - timedelta(days=days)
        self.sudo().search([('is_read', '=', True), ('create_date', '<', limit)]).unlink()


def is_within(now_hours, start, end):
    """True if `now_hours` (float, 0-24) is in [start, end), supporting ranges over midnight."""
    if start == end:
        return False
    if start < end:
        return start <= now_hours < end
    return now_hours >= start or now_hours < end


def user_now_hours(user):
    tz = pytz.timezone(user.tz or 'UTC')
    now = datetime.now(pytz.utc).astimezone(tz)
    return now.hour + now.minute / 60.0, now.weekday()
