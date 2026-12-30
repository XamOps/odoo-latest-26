# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'xammer_crm_hierarchy')
class TestCrmHierarchy(TransactionCase):

    @classmethod
    def _user(cls, login, *group_xmlids):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'email': f'{login}@example.com',
            'group_ids': [Command.set([cls.env.ref(x).id for x in group_xmlids])],
        })

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sp = 'sales_team.group_sale_salesman'
        tl = 'xammer_crm_hierarchy.group_crm_team_leader'
        sm = 'xammer_crm_hierarchy.group_crm_sales_manager'
        head = 'xammer_crm_hierarchy.group_crm_head_of_sales'
        cls.sp_a1 = cls._user('sp_a1', sp)
        cls.sp_a2 = cls._user('sp_a2', sp)
        cls.sp_b = cls._user('sp_b', sp)
        cls.tl_a = cls._user('tl_a', tl)
        cls.tl_b = cls._user('tl_b', tl)
        cls.sm = cls._user('sm_ab', sm)       # manages teams A and A2, not B
        cls.head = cls._user('head', head)
        cls.crm_admin = cls._user('crm_admin', 'sales_team.group_sale_manager')

        Team = cls.env['crm.team']
        cls.team_a = Team.create({'name': 'Team A', 'user_id': cls.tl_a.id, 'sales_manager_id': cls.sm.id})
        cls.team_a2 = Team.create({'name': 'Team A2', 'sales_manager_id': cls.sm.id})
        cls.team_b = Team.create({'name': 'Team B', 'user_id': cls.tl_b.id})
        Member = cls.env['crm.team.member']
        for team, user in ((cls.team_a, cls.sp_a1), (cls.team_a, cls.sp_a2), (cls.team_b, cls.sp_b)):
            Member.create({'crm_team_id': team.id, 'user_id': user.id})

        Lead = cls.env['crm.lead']
        cls.lead_a1 = Lead.create({'name': 'A1', 'user_id': cls.sp_a1.id, 'team_id': cls.team_a.id})
        cls.lead_a2 = Lead.create({'name': 'A2', 'user_id': cls.sp_a2.id, 'team_id': cls.team_a.id})
        cls.lead_a2b = Lead.create({'name': 'A2 team', 'user_id': False, 'team_id': cls.team_a2.id})
        cls.lead_b = Lead.create({'name': 'B', 'user_id': cls.sp_b.id, 'team_id': cls.team_b.id})
        cls.env.flush_all()
        cls.env.invalidate_all()

    def _visible(self, user, *leads):
        ids = [lead.id for lead in leads]
        return self.env['crm.lead'].with_user(user).search([('id', 'in', ids)])

    # 1
    def test_01_salesperson_sees_own_lead(self):
        self.assertIn(self.lead_a1, self._visible(self.sp_a1, self.lead_a1))

    # 2
    def test_02_salesperson_sees_same_team_lead(self):
        lead = self.lead_a2.with_user(self.sp_a1)
        self.assertEqual(lead.name, 'A2')
        self.assertIn(self.lead_a2, self._visible(self.sp_a1, self.lead_a2))

    # 3
    def test_03_salesperson_cannot_see_other_team(self):
        self.assertFalse(self._visible(self.sp_a1, self.lead_b))
        with self.assertRaises(AccessError):
            self.lead_b.with_user(self.sp_a1).read(['name'])

    # 4
    def test_04_salesperson_cannot_edit_other_lead(self):
        with self.assertRaises(AccessError):
            self.lead_a2.with_user(self.sp_a1).write({'name': 'hijack'})
        self.lead_a1.with_user(self.sp_a1).write({'name': 'A1 edited'})  # own lead is fine

    # 5
    def test_05_team_leader_manages_own_team(self):
        leads = self._visible(self.tl_a, self.lead_a1, self.lead_a2)
        self.assertEqual(leads, self.lead_a1 | self.lead_a2)
        leads.with_user(self.tl_a).write({'description': 'checked'})

    # 6
    def test_06_team_leader_cannot_access_other_team(self):
        self.assertFalse(self._visible(self.tl_a, self.lead_b))
        with self.assertRaises(AccessError):
            self.lead_b.with_user(self.tl_a).write({'name': 'x'})

    # 7
    def test_07_sales_manager_manages_all_assigned_teams(self):
        leads = self.lead_a1 | self.lead_a2 | self.lead_a2b
        self.assertEqual(self._visible(self.sm, *leads), leads)
        leads.with_user(self.sm).write({'description': 'managed'})

    # 8
    def test_08_sales_manager_cannot_access_unrelated_team(self):
        self.assertFalse(self._visible(self.sm, self.lead_b))
        with self.assertRaises(AccessError):
            self.lead_b.with_user(self.sm).write({'name': 'x'})

    # 9
    def test_09_head_of_sales_sees_everything(self):
        leads = self.lead_a1 | self.lead_a2 | self.lead_a2b | self.lead_b
        self.assertEqual(self._visible(self.head, *leads), leads)
        self.lead_b.with_user(self.head).write({'description': 'head'})
        self.lead_b.with_user(self.head).write({'team_id': self.team_a.id})  # cross-team reassignment

    # 10
    def test_10_salesperson_cannot_reassign(self):
        with self.assertRaises(AccessError):  # another salesperson's lead
            self.lead_a2.with_user(self.sp_a1).write({'user_id': self.sp_a1.id})
        with self.assertRaises(AccessError):  # giving away an own lead
            self.lead_a1.with_user(self.sp_a1).write({'user_id': self.sp_a2.id})
        with self.assertRaises(AccessError):  # moving it to a team they are not in
            self.lead_a1.with_user(self.sp_a1).write({'team_id': self.team_b.id})

    # 11
    def test_11_team_leader_reassigns_within_team(self):
        self.lead_a1.with_user(self.tl_a).with_context(
            xammer_transfer_reason='holiday cover').write({'user_id': self.sp_a2.id})
        self.assertEqual(self.lead_a1.user_id, self.sp_a2)
        history = self.env['crm.lead.owner.history'].search([('lead_id', '=', self.lead_a1.id)])
        self.assertEqual(len(history), 1)
        self.assertEqual(history.previous_user_id, self.sp_a1)
        self.assertEqual(history.new_user_id, self.sp_a2)
        self.assertEqual(history.changed_by_id, self.tl_a)
        self.assertEqual(history.reason, 'holiday cover')
        with self.assertRaises(AccessError):  # not out of their own team
            self.lead_a1.with_user(self.tl_a).write({'team_id': self.team_b.id})

    # 12
    def test_12_crm_administrator_keeps_full_access(self):
        leads = self.lead_a1 | self.lead_b
        self.assertEqual(self._visible(self.crm_admin, *leads), leads)
        self.lead_b.with_user(self.crm_admin).write({'user_id': self.sp_a1.id, 'team_id': self.team_a.id})
        self.lead_b.with_user(self.crm_admin).unlink()

    def test_13_salesperson_claims_unassigned_team_lead_only(self):
        lead = self.env['crm.lead'].create({'name': 'queue', 'user_id': False, 'team_id': self.team_a.id})
        lead.with_user(self.sp_a1).write({'user_id': self.sp_a1.id})
        self.assertEqual(lead.user_id, self.sp_a1)
        other = self.env['crm.lead'].create({'name': 'queue B', 'user_id': False, 'team_id': self.team_b.id})
        self.assertFalse(self._visible(self.sp_a1, other))
