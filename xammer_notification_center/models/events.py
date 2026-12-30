# -*- coding: utf-8 -*-
"""Event triggers. Each one calls xammer.notification._xammer_notify, which applies recipient
filtering, preferences, access checks and de-duplication centrally."""
from odoo import _, api, models
from odoo.tools import html2plaintext


def notify(env, *args, **kwargs):
    return env['xammer.notification']._xammer_notify(*args, **kwargs)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        for lead in leads:
            label = _("opportunity") if lead.type == 'opportunity' else _("lead")
            if lead.user_id:
                notify(self.env, lead.user_id, 'crm.lead_assigned',
                       _("New %(type)s assigned to you: %(name)s", type=label, name=lead.name),
                       lead.partner_name or lead.contact_name or '', record=lead,
                       priority='important', category='crm', event_key='lead-assigned-%d-%d' % (lead.id, lead.user_id.id))
            leader = lead.team_id.user_id
            if lead.type == 'opportunity' and leader and leader != lead.user_id:
                notify(self.env, leader, 'crm.opportunity_new',
                       _("New opportunity in %(team)s: %(name)s", team=lead.team_id.name, name=lead.name),
                       lead.user_id.name or _("Unassigned"), record=lead, category='crm')
        return leads

    def write(self, vals):
        before = {lead.id: (lead.user_id, lead.stage_id) for lead in self} if (
            'user_id' in vals or 'stage_id' in vals) else {}
        result = super().write(vals)
        for lead in self.filtered(lambda l: l.id in before):
            old_user, old_stage = before[lead.id]
            if 'user_id' in vals and lead.user_id != old_user:
                if lead.user_id:
                    notify(self.env, lead.user_id, 'crm.lead_assigned',
                           _("Lead assigned to you: %s", lead.name),
                           _("Previously owned by %s", old_user.name) if old_user else '',
                           record=lead, priority='important', category='crm')
                if old_user:
                    notify(self.env, old_user, 'crm.lead_transferred',
                           _("Lead transferred: %s", lead.name),
                           _("Now owned by %s", lead.user_id.name) if lead.user_id else _("Returned to the team queue"),
                           record=lead, category='crm')
            if 'stage_id' in vals and lead.stage_id != old_stage and lead.user_id:
                notify(self.env, lead.user_id, 'crm.stage_changed',
                       _("%(name)s moved to %(stage)s", name=lead.name, stage=lead.stage_id.name),
                       _("From %s", old_stage.name) if old_stage else '', record=lead, category='crm')
        return result


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for order in orders.filtered('user_id'):
            notify(self.env, order.user_id, 'sale.quotation_assigned',
                   _("Quotation assigned to you: %s", order.name), order.partner_id.name,
                   record=order, category='sales')
        return orders

    def write(self, vals):
        before = {o.id: o.user_id for o in self} if 'user_id' in vals else {}
        result = super().write(vals)
        for order in self.filtered(lambda o: o.id in before and o.user_id and o.user_id != before[o.id]):
            notify(self.env, order.user_id, 'sale.quotation_assigned',
                   _("Quotation assigned to you: %s", order.name), order.partner_id.name,
                   record=order, category='sales')
        return result

    def action_confirm(self):
        result = super().action_confirm()
        for order in self.filtered(lambda o: o.state == 'sale' and o.user_id):
            notify(self.env, order.user_id, 'sale.order_confirmed',
                   _("Sales order confirmed: %s", order.name),
                   _("%(customer)s, %(amount)s", customer=order.partner_id.name,
                     amount=order.currency_id.format(order.amount_total)),
                   record=order, priority='important', category='sales', event_key='so-confirmed-%d' % order.id)
        return result

    def _action_cancel(self):
        result = super()._action_cancel()
        for order in self.filtered(lambda o: o.state == 'cancel' and o.user_id):
            notify(self.env, order.user_id, 'sale.order_cancelled',
                   _("Order cancelled: %s", order.name), order.partner_id.name,
                   record=order, priority='important', category='sales')
        return result


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    def _xammer_notify_assigned(self):
        for activity in self.filtered(lambda a: a.user_id and a.res_model and a.res_id):
            record = self.env[activity.res_model].browse(activity.res_id)
            what = activity.summary or activity.activity_type_id.name or _("Activity")
            notify(self.env, activity.user_id, 'activity.assigned',
                   _("New activity: %s", what),
                   _("%(record)s, due %(date)s", record=activity.res_name or '', date=activity.date_deadline),
                   record=record, priority='important', category='activity',
                   event_key='activity-assigned-%d-%d' % (activity.id, activity.user_id.id))

    @api.model_create_multi
    def create(self, vals_list):
        activities = super().create(vals_list)
        activities._xammer_notify_assigned()
        return activities

    def write(self, vals):
        before = {a.id: a.user_id for a in self} if 'user_id' in vals else {}
        result = super().write(vals)
        if before:
            self.filtered(lambda a: a.user_id != before[a.id])._xammer_notify_assigned()
        return result


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    def _notify_thread(self, message, msg_vals=False, **kwargs):
        """Mentions and direct notifications on business records.

        Users set to "Handle in Odoo" already get Odoo's own Inbox notification and Web Push,
        so only users who receive notifications by email are handled here (no duplicates).
        Discuss channels are left entirely to Discuss.
        """
        recipients = super()._notify_thread(message, msg_vals=msg_vals, **kwargs)
        if self._name == 'discuss.channel' or not self or len(self) != 1:
            return recipients
        values = msg_vals or {}
        if (values.get('message_type') or message.message_type) not in ('comment', 'email'):
            return recipients
        author = message.author_id
        partner_ids = values.get('partner_ids') or message.partner_ids.ids
        users = self.env['res.users'].sudo().search([
            ('partner_id', 'in', partner_ids), ('share', '=', False), ('notification_type', '=', 'email')])
        sender = author.user_ids[:1] if author else self.env['res.users']
        body = html2plaintext(values.get('body') or message.body or '')[:200]
        users = users - sender
        if users:
            notify(self.env, users, 'mail.mention',
                   _("%(author)s mentioned you on %(record)s",
                     author=author.name or _("Someone"), record=self.display_name),
                   body, record=self, sender=sender, priority='important', category='mention',
                   event_key='mention-%d' % message.id)
        # New message on a lead, for its owner (when not already notified above)
        if self._name == 'crm.lead' and self.user_id and self.user_id not in users and self.user_id != sender \
                and message.subtype_id == self.env.ref('mail.mt_comment'):
            notify(self.env, self.user_id, 'crm.message',
                   _("New message on %s", self.display_name), body, record=self, sender=sender,
                   category='mention', event_key='lead-msg-%d' % message.id)
        return recipients


class CalendarEvent(models.Model):
    _inherit = 'calendar.event'

    def _xammer_attendee_users(self, partners=None):
        # Respect Odoo's own "do not notify attendees" flag (imports, synchronisations, ...)
        if self.env.context.get('no_mail_to_attendees'):
            return self.env['res.users']
        partners = self.partner_ids if partners is None else partners
        return partners.user_ids.filtered(lambda u: not u.share)

    @api.model_create_multi
    def create(self, vals_list):
        events = super().create(vals_list)
        for event in events:
            notify(self.env, event._xammer_attendee_users(), 'calendar.invitation',
                   _("Meeting invitation: %s", event.name), event.display_time or '',
                   record=event, priority='important', category='calendar')
        return events

    def write(self, vals):
        watched = {'start', 'stop', 'name', 'location', 'videocall_location', 'allday'} & set(vals)
        before = {e.id: e.partner_ids for e in self} if 'partner_ids' in vals else {}
        result = super().write(vals)
        for event in self:
            added = event.partner_ids - before[event.id] if event.id in before else self.env['res.partner']
            if added:
                notify(self.env, event._xammer_attendee_users(added), 'calendar.invitation',
                       _("Meeting invitation: %s", event.name), event.display_time or '',
                       record=event, priority='important', category='calendar')
            if watched:
                notify(self.env, event._xammer_attendee_users(event.partner_ids - added), 'calendar.updated',
                       _("Meeting updated: %s", event.name), event.display_time or '',
                       record=event, category='calendar')
            if 'active' in vals and not vals['active']:
                notify(self.env, event._xammer_attendee_users(), 'calendar.cancelled',
                       _("Meeting cancelled: %s", event.name), event.display_time or '',
                       category='calendar', priority='important')
        return result

    def unlink(self):
        for event in self:
            # the record will be gone: notify without a link
            notify(self.env, event._xammer_attendee_users(), 'calendar.cancelled',
                   _("Meeting cancelled: %s", event.name), event.display_time or '',
                   category='calendar', priority='important')
        return super().unlink()


class ResUsersAdminEvents(models.Model):
    _inherit = 'res.users'

    WATCHED_GROUPS = ('base.group_system', 'base.group_erp_manager', 'sales_team.group_sale_manager')

    def _xammer_admins(self):
        return self.env.ref('base.group_system').sudo().all_user_ids.filtered(lambda u: u.active and not u.share)

    def _xammer_watched(self):
        groups = [self.env.ref(x, raise_if_not_found=False) for x in self.WATCHED_GROUPS]
        return {user.id: {g.id for g in groups if g and g in user.all_group_ids} for user in self}

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        internal = users.filtered(lambda u: not u.share)
        if internal:
            admins = self._xammer_admins()
            for user in internal:
                notify(self.env, admins, 'admin.user_created', _("New user account: %s", user.name),
                       user.login, record=user, category='admin')
        return users

    def write(self, vals):
        track = 'group_ids' in vals and not self.env.context.get('install_mode')
        before = self._xammer_watched() if track else {}
        result = super().write(vals)
        if track:
            after = self._xammer_watched()
            admins = self._xammer_admins()
            for user in self:
                added = after[user.id] - before[user.id]
                if added:
                    names = ', '.join(self.env['res.groups'].browse(sorted(added)).mapped('full_name'))
                    notify(self.env, admins, 'admin.access_granted',
                           _("Administrative access granted to %s", user.name), names,
                           record=user, priority='urgent', category='admin')
        return result
