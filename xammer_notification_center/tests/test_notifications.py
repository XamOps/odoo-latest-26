# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

from odoo import Command, fields
from odoo.addons.mail.models import mail_thread
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import TransactionCase

ENGINE = 'odoo.addons.xammer_notification_center.models.res_users.user_now_hours'


@tagged('post_install', '-at_install', 'xammer_notification_center')
class TestNotificationCenter(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('mail.web_push_vapid_private_key', 'test-private')
        cls.env['ir.config_parameter'].sudo().set_param('mail.web_push_vapid_public_key', 'test-public')

        def user(login, *groups, notif='email'):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login.title(), 'login': login, 'email': f'{login}@example.com',
                'notification_type': notif, 'tz': 'UTC',
                'group_ids': [Command.set([cls.env.ref(g).id for g in ('base.group_user',) + groups])],
            })
        cls.alice = user('alice', 'sales_team.group_sale_manager')     # sees all leads
        cls.bob = user('bob', 'sales_team.group_sale_manager')
        cls.carol = user('carol', 'sales_team.group_sale_salesman')    # own leads only
        cls.Notif = cls.env['xammer.notification']
        cls.lead = cls.env['crm.lead'].create({'name': 'Big deal', 'user_id': cls.alice.id})
        assigned = cls.Notif.sudo().search([('user_id', '=', cls.alice.id)])
        assert assigned.event_type == 'crm.lead_assigned'   # creating the lead notified its owner
        assigned.unlink()

    def notifs(self, user, **domain):
        dom = [('user_id', '=', user.id)] + [(k, '=', v) for k, v in domain.items()]
        return self.Notif.sudo().search(dom)

    def add_device(self, user):
        return self.env['mail.push.device'].sudo().create({
            'partner_id': user.partner_id.id, 'endpoint': f'https://push.example.com/{user.login}',
            'keys': json.dumps({'p256dh': 'x', 'auth': 'y'})})

    def bus_types(self, user):
        self.env.cr.precommit.run()   # bus messages are written when the transaction commits
        rows = self.env['bus.bus'].sudo().search([('channel', 'like', f'"res.partner",{user.partner_id.id}]')])
        return [json.loads(r.message)['type'] for r in rows]

    # 1. Direct message: Odoo's own Discuss notification and Web Push are used (not duplicated)
    def test_01_direct_message_uses_native_push(self):
        self.add_device(self.alice)
        chat = self.env['discuss.channel'].with_user(self.bob)._get_or_create_chat([self.alice.partner_id.id])
        with patch.object(mail_thread, 'push_to_end_point') as push:
            chat.with_user(self.bob).message_post(body='Hello Alice', message_type='comment',
                                                  subtype_xmlid='mail.mt_comment')
        self.assertTrue(push.called, "Discuss must push the direct message to Alice's device")
        self.assertIn('Hello Alice', push.call_args.kwargs['payload'])
        self.assertFalse(self.notifs(self.alice), "no duplicate bell notification for chat messages")

    # 2. Activity assignment, in real time on the recipient's own channel
    def test_02_activity_assignment(self):
        self.lead.with_user(self.bob).activity_schedule('mail.mail_activity_data_todo', user_id=self.alice.id,
                                                        summary='Call back')
        notif = self.notifs(self.alice, event_type='activity.assigned')
        self.assertEqual(len(notif), 1)
        self.assertEqual((notif.res_model, notif.res_id, notif.sender_id), ('crm.lead', self.lead.id, self.bob))
        self.assertIn('xammer.notification/new', self.bus_types(self.alice))
        self.assertNotIn('xammer.notification/new', self.bus_types(self.bob))
        self.lead.with_user(self.alice).activity_schedule('mail.mail_activity_data_todo', user_id=self.alice.id)
        self.assertEqual(len(self.notifs(self.alice, event_type='activity.assigned')), 1, "not for own activities")

    # 3. Mention on a lead, only for people allowed to open the lead
    def test_03_mention_respects_record_access(self):
        self.lead.with_user(self.bob).message_post(
            body='Please check', message_type='comment', subtype_xmlid='mail.mt_comment',
            partner_ids=[self.alice.partner_id.id, self.carol.partner_id.id])
        self.assertEqual(len(self.notifs(self.alice, event_type='mail.mention')), 1)
        self.assertFalse(self.notifs(self.carol), "Carol cannot read Alice's lead, so she is not told about it")

    def test_04_inbox_users_keep_native_inbox(self):
        self.alice.notification_type = 'inbox'
        self.lead.with_user(self.bob).message_post(
            body='Ping', message_type='comment', subtype_xmlid='mail.mt_comment',
            partner_ids=[self.alice.partner_id.id])
        self.assertFalse(self.notifs(self.alice, event_type='mail.mention'), "Inbox already notifies them")

    # 5. Web Push, quiet hours and Do Not Disturb
    def test_05_push_quiet_hours_and_dnd(self):
        self.add_device(self.alice)
        Push = self.env['mail.push'].sudo()
        with patch(ENGINE, return_value=(12.0, 2)):
            n1 = self.Notif._xammer_notify(self.alice, 'x', 'Normal', sender=self.bob)
        self.assertEqual(n1.delivery_state, 'pushed')
        payload = json.loads(Push.search([], order='id desc', limit=1).payload)
        self.assertEqual(payload['title'], 'Normal')
        self.alice.write({'xammer_quiet_hours': True, 'xammer_quiet_start': 11.0, 'xammer_quiet_end': 13.0})
        count = Push.search_count([])
        with patch(ENGINE, return_value=(12.0, 2)):
            n2 = self.Notif._xammer_notify(self.alice, 'x', 'Quiet', sender=self.bob)
            n3 = self.Notif._xammer_notify(self.alice, 'x', 'Urgent', sender=self.bob, priority='urgent')
        self.assertEqual((n2.delivery_state, n3.delivery_state), ('quiet', 'pushed'))
        self.alice.xammer_dnd = True
        self.assertEqual(self.alice.manual_im_status, 'busy', "DND is Odoo's own status")
        n4 = self.Notif._xammer_notify(self.alice, 'x', 'DND urgent', sender=self.bob, priority='urgent')
        self.assertEqual(n4.delivery_state, 'quiet')
        self.assertEqual(Push.search_count([]), count + 1, "only the urgent one was pushed")
        self.alice.xammer_notify_push = False
        self.alice.xammer_dnd = False
        n5 = self.Notif._xammer_notify(self.alice, 'x', 'No push', sender=self.bob, priority='urgent')
        self.assertEqual(n5.delivery_state, 'delivered')

    # 7. Opening a notification goes through Odoo's own access-checked route
    def test_06_open_record(self):
        n = self.Notif._xammer_notify(self.alice, 'x', 'Open me', record=self.lead, sender=self.bob)
        action = n.with_user(self.alice).action_open()
        self.assertEqual(action['url'], f'/mail/view?model=crm.lead&res_id={self.lead.id}')
        self.assertTrue(n.is_read)

    # 8. Privacy
    def test_07_privacy(self):
        n = self.Notif._xammer_notify(self.alice, 'x', 'Private', sender=self.bob)
        as_bob = self.Notif.with_user(self.bob)
        self.assertFalse(as_bob.search([('id', '=', n.id)]))
        with self.assertRaises(AccessError):
            n.with_user(self.bob).read(['title'])
        with self.assertRaises(AccessError):
            n.with_user(self.bob).action_mark_read()
        with self.assertRaises(AccessError):
            n.with_user(self.alice).write({'title': 'changed'})
        with self.assertRaises(AccessError):
            self.Notif.with_user(self.alice).create({'user_id': self.bob.id, 'event_type': 'x', 'title': 'fake'})
        data = as_bob.xammer_systray_data()
        self.assertFalse(data['notifications'])
        alice_admin = self.env.ref('base.user_admin')
        self.assertFalse(self.Notif.with_user(alice_admin).search([('id', '=', n.id)]), "not even for admins")

    # 9. Read / unread
    def test_08_read_unread(self):
        for i in range(3):
            self.Notif._xammer_notify(self.alice, 'x', f'N{i}', sender=self.bob)
        Mine = self.Notif.with_user(self.alice)
        self.assertEqual(Mine.xammer_systray_data()['unread'], 3)
        Mine.search([], limit=1).action_mark_read()
        self.assertEqual(Mine.xammer_systray_data()['unread'], 2)
        Mine.action_mark_all_read()
        self.assertEqual(Mine.xammer_systray_data()['unread'], 0)
        Mine.search([], limit=1).action_clear()
        self.assertEqual(Mine.search_count([]), 2)

    # 10. Preferences (categories, priority, sound flag for the client)
    def test_09_preferences(self):
        self.alice.with_user(self.alice).write({'xammer_cat_crm': False, 'xammer_notify_sound': False})
        self.lead.with_user(self.bob).write({'user_id': self.bob.id})
        self.assertFalse(self.notifs(self.alice, category='crm'))
        self.assertFalse(self.Notif.with_user(self.alice).xammer_systray_data()['prefs']['sound'])
        self.alice.xammer_min_priority = 'urgent'
        self.assertFalse(self.Notif._xammer_notify(self.alice, 'x', 'Too low', sender=self.bob, priority='important'))

    def test_10_no_duplicates(self):
        for _i in range(2):
            self.Notif._xammer_notify(self.alice, 'x', 'Once', sender=self.bob, event_key='k1')
        self.assertEqual(len(self.notifs(self.alice)), 1)

    # Business events
    def test_11_crm_and_sales_events(self):
        self.lead.with_user(self.bob).write({'user_id': self.carol.id})
        self.assertEqual(len(self.notifs(self.carol, event_type='crm.lead_assigned')), 1)
        self.assertEqual(len(self.notifs(self.alice, event_type='crm.lead_transferred')), 1)
        partner = self.env['res.partner'].create({'name': 'Customer'})
        order = self.env['sale.order'].with_user(self.bob).create({'partner_id': partner.id, 'user_id': self.alice.id})
        self.assertEqual(len(self.notifs(self.alice, event_type='sale.quotation_assigned')), 1)
        product = self.env['product.product'].create({'name': 'Service', 'list_price': 10})
        order.write({'order_line': [Command.create({'product_id': product.id})]})
        order.with_user(self.bob).action_confirm()
        self.assertEqual(len(self.notifs(self.alice, event_type='sale.order_confirmed')), 1)

    def test_12_calendar_and_admin_events(self):
        event = self.env['calendar.event'].with_user(self.bob).create({
            'name': 'Review', 'start': fields.Datetime.now(), 'stop': fields.Datetime.now(),
            'partner_ids': [Command.set([self.alice.partner_id.id, self.bob.partner_id.id])]})
        self.assertEqual(len(self.notifs(self.alice, event_type='calendar.invitation')), 1)
        self.assertFalse(self.notifs(self.bob, event_type='calendar.invitation'), "not the organiser")
        event.with_user(self.bob).write({'location': 'Room 2'})
        self.assertEqual(len(self.notifs(self.alice, event_type='calendar.updated')), 1)
        admin = self.env.ref('base.user_admin')
        self.carol.write({'group_ids': [Command.link(self.env.ref('base.group_system').id)]})
        self.assertTrue(self.notifs(admin, event_type='admin.access_granted'))

    def test_13_activity_deadlines_cron(self):
        activity = self.lead.with_user(self.bob).activity_schedule(
            'mail.mail_activity_data_todo', user_id=self.alice.id, date_deadline=fields.Date.today())
        self.Notif._cron_activity_deadlines()
        self.Notif._cron_activity_deadlines()
        self.assertEqual(len(self.notifs(self.alice, event_type='activity.due')), 1)
        activity.date_deadline = fields.Date.subtract(fields.Date.today(), days=1)
        self.Notif._cron_activity_deadlines()
        self.assertEqual(len(self.notifs(self.alice, event_type='activity.overdue')), 1)


@tagged('post_install', '-at_install', 'xammer_notification_center')
class TestNotificationBellUi(HttpCase):

    def test_bell_shows_new_notification_without_refresh(self):
        self.start_tour('/odoo', 'xammer_notification_bell', login='admin')
