# -*- coding: utf-8 -*-
from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.xammer_crm_hierarchy.models.access_grant import Resolver


@tagged('post_install', '-at_install', 'xammer_crm_hierarchy')
class TestCrmPermissions(TransactionCase):
    """Organisation used by every test:

    Manager A ── Team A1 (TL A1): Emp A1, Emp A2        Manager B ── Team B (TL B): Emp B1
              ├─ Team A2 (TL A2): Emp A3
              └─ Team A3 (no TL): Emp A5
    """

    # ------------------------------------------------------------------ fixtures
    @classmethod
    def _user(cls, login, *groups):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'email': f'{login}@example.com',
            'group_ids': [Command.set([cls.env.ref(g).id for g in groups])],
        })

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        emp, tl, sm = ('sales_team.group_sale_salesman', 'xammer_crm_hierarchy.group_crm_team_leader',
                       'xammer_crm_hierarchy.group_crm_sales_manager')
        U = cls._user
        cls.mgr_a, cls.mgr_b = U('mgr_a', sm), U('mgr_b', sm)
        cls.tl_a1, cls.tl_a2, cls.tl_b = U('tl_a1', tl), U('tl_a2', tl), U('tl_b', tl)
        cls.emp_a1, cls.emp_a2, cls.emp_a3 = U('emp_a1', emp), U('emp_a2', emp), U('emp_a3', emp)
        cls.emp_a5, cls.emp_b1 = U('emp_a5', emp), U('emp_b1', emp)
        cls.head = U('head', 'xammer_crm_hierarchy.group_crm_head_of_sales')
        cls.crm_admin = U('crm_admin', 'sales_team.group_sale_manager')

        Team = cls.env['crm.team']
        cls.team_a1 = Team.create({'name': 'A1', 'user_id': cls.tl_a1.id, 'sales_manager_id': cls.mgr_a.id})
        cls.team_a2 = Team.create({'name': 'A2', 'user_id': cls.tl_a2.id, 'sales_manager_id': cls.mgr_a.id})
        cls.team_a3 = Team.create({'name': 'A3', 'sales_manager_id': cls.mgr_a.id})   # no Team Leader
        cls.team_b = Team.create({'name': 'B', 'user_id': cls.tl_b.id, 'sales_manager_id': cls.mgr_b.id})
        Member = cls.env['crm.team.member']
        for team, user in ((cls.team_a1, cls.emp_a1), (cls.team_a1, cls.emp_a2), (cls.team_a2, cls.emp_a3),
                           (cls.team_a3, cls.emp_a5), (cls.team_b, cls.emp_b1)):
            Member.create({'crm_team_id': team.id, 'user_id': user.id})

        Lead = cls.env['crm.lead']

        def lead(name, user, team=False, revenue=0):
            return Lead.create({'name': name, 'type': 'opportunity', 'user_id': user.id if user else False,
                                'team_id': team.id if team else False, 'expected_revenue': revenue})
        cls.l_a1 = lead('L emp_a1', cls.emp_a1, cls.team_a1, 100)
        cls.l_a2 = lead('L emp_a2', cls.emp_a2, cls.team_a1, 200)
        cls.l_a3 = lead('L emp_a3', cls.emp_a3, cls.team_a2, 300)
        cls.l_a5 = lead('L emp_a5', cls.emp_a5, cls.team_a3, 500)
        cls.l_b1 = lead('L emp_b1', cls.emp_b1, cls.team_b, 700)
        cls.l_tl_a1 = lead('L tl_a1', cls.tl_a1, False, 1000)
        cls.l_tl_a2 = lead('L tl_a2', cls.tl_a2, False, 1100)
        cls.l_tl_b = lead('L tl_b', cls.tl_b, False, 1200)
        cls.l_mgr_a = lead('L mgr_a', cls.mgr_a, False, 2000)
        cls.l_mgr_b = lead('L mgr_b', cls.mgr_b, False, 2100)
        cls.l_queue = lead('L unassigned A1', None, cls.team_a1)
        cls.all_leads = (cls.l_a1 | cls.l_a2 | cls.l_a3 | cls.l_a5 | cls.l_b1 | cls.l_tl_a1 | cls.l_tl_a2 |
                         cls.l_tl_b | cls.l_mgr_a | cls.l_mgr_b | cls.l_queue)
        cls._apply()

    @classmethod
    def _apply(cls):
        """What happens at the end of every request: queued rebuild of the effective access."""
        cls.env.flush_all()
        cls.env.cr.precommit.run()
        cls.env.invalidate_all()

    def apply(self):
        self._apply()

    # ------------------------------------------------------------------ helpers
    def seen(self, user):
        leads = self.env['crm.lead'].with_user(user).with_context(active_test=False).search(
            [('id', 'in', self.all_leads.ids)])
        return set(leads.mapped('name'))

    def names(self, *leads):
        return {lead.name for lead in leads}

    def role(self, role, code):
        return self.env['xammer.crm.permission'].search(
            [('level', '=', 'role'), ('role', '=', role), ('code', '=', code)])

    def set_role(self, role, code, **vals):
        self.role(role, code).write(vals)
        self.apply()

    def override(self, level, code, enabled, role=None, team=None, user=None, scope=None, reason='test'):
        rec = self.env['xammer.crm.permission'].create({
            'level': level, 'code': code, 'enabled': enabled, 'role': role,
            'team_id': team.id if team else False, 'user_id': user.id if user else False,
            'scope_id': self.env.ref('xammer_crm_hierarchy.scope_%s' % scope).id if scope else False,
            'reason': reason})
        self.apply()
        return rec

    def can(self, user, lead, action):
        """True if `action` ('read', 'write', 'unlink') succeeds for the user on this lead."""
        try:
            with self.env.cr.savepoint():
                rec = lead.with_user(user)
                if action == 'read':
                    rec.read(['name'])
                elif action == 'write':
                    rec.write({'description': 'x'})
                elif action == 'unlink':
                    rec.unlink()
                else:
                    getattr(rec, action)()
            return True
        except (AccessError, UserError):
            return False

    # =================================================================== 1-3 defaults
    def test_01_default_employee(self):
        self.assertEqual(self.seen(self.emp_a1), self.names(self.l_a1))       # own leads only
        self.assertTrue(self.can(self.emp_a1, self.l_a1, 'write'))
        self.assertFalse(self.can(self.emp_a1, self.l_a2, 'read'))             # teammate
        self.assertFalse(self.can(self.emp_a1, self.l_tl_a1, 'read'))          # own Team Leader
        self.assertFalse(self.can(self.emp_a1, self.l_queue, 'read'))          # unassigned queue (D3 off)
        self.assertFalse(self.can(self.emp_a1, self.l_a1, 'unlink'))           # delete disabled
        mine = self.env['crm.lead'].with_user(self.emp_a1).create({'name': 'mine'})   # create for self
        self.assertEqual(mine.user_id, self.emp_a1)
        with self.assertRaises(AccessError):                                   # not for someone else
            self.env['crm.lead'].with_user(self.emp_a1).create({'name': 'x', 'user_id': self.emp_a2.id})
        with self.assertRaises(AccessError):                                   # no reassignment
            self.l_a1.with_user(self.emp_a1).write({'user_id': self.emp_a2.id})
        self.assertFalse(self.can(self.emp_a1, self.l_a1, 'action_archive'))   # archive: configurable, off

    def test_02_default_team_leader(self):
        expected = self.names(self.l_a1, self.l_a2, self.l_tl_a1, self.l_queue)
        self.assertEqual(self.seen(self.tl_a1), expected)
        self.assertTrue(self.can(self.tl_a1, self.l_a2, 'write'))
        self.assertFalse(self.can(self.tl_a1, self.l_a2, 'unlink'))            # delete: configurable, off
        self.assertFalse(self.can(self.tl_a1, self.l_mgr_a, 'read'))           # never the manager's leads
        self.assertTrue(self.can(self.tl_a1, self.l_a2, 'action_archive'))
        self.l_a2.with_user(self.tl_a1).write({'user_id': self.emp_a1.id})     # reassign inside own team
        with self.assertRaises(AccessError):                                   # not to another team
            self.l_a1.with_user(self.tl_a1).write({'user_id': self.emp_b1.id})
        self.l_queue.with_user(self.tl_a1).write({'user_id': self.emp_a2.id})  # distribute the queue
        self.assertEqual(self.l_queue.user_id, self.emp_a2)

    def test_03_default_sales_manager(self):
        expected = self.names(self.l_a1, self.l_a2, self.l_a3, self.l_a5, self.l_tl_a1, self.l_tl_a2,
                              self.l_mgr_a, self.l_queue)
        self.assertEqual(self.seen(self.mgr_a), expected)                      # incl. team without a TL
        self.assertFalse(self.can(self.mgr_a, self.l_mgr_b, 'read'))           # unrelated manager
        self.assertFalse(self.can(self.mgr_a, self.l_b1, 'read'))
        self.assertTrue(self.can(self.mgr_a, self.l_a5, 'write'))
        self.assertFalse(self.can(self.mgr_a, self.l_a5, 'unlink'))
        self.l_a1.with_user(self.mgr_a).write({'user_id': self.emp_a3.id})     # across managed teams
        with self.assertRaises(AccessError):
            self.l_a3.with_user(self.mgr_a).write({'user_id': self.emp_b1.id})
        self.assertEqual(self.seen(self.mgr_b), self.names(self.l_b1, self.l_tl_b, self.l_mgr_b))

    # =================================================================== 4 independence
    def test_04_permissions_are_independent(self):
        self.set_role('leader', 'edit', enabled=False)                         # view stays on
        self.assertTrue(self.can(self.tl_a1, self.l_a2, 'read'))
        self.assertFalse(self.can(self.tl_a1, self.l_a2, 'write'))
        self.assertTrue(self.can(self.tl_a1, self.l_a2, 'action_archive'))     # archive does not need edit
        self.set_role('leader', 'edit', enabled=True)
        self.set_role('leader', 'delete', enabled=True, reason='approved by management')
        self.assertTrue(self.can(self.tl_a1, self.l_a2, 'unlink'))             # delete without other changes
        self.assertFalse(self.can(self.tl_a1, self.l_a3, 'unlink'))            # still only own team
        self.set_role('leader', 'reassign', enabled=False)
        with self.assertRaises(AccessError):
            self.l_a1.with_user(self.tl_a1).write({'user_id': self.emp_a2.id})
        self.assertTrue(self.can(self.tl_a1, self.l_a1, 'write'))              # still can edit
        self.set_role('manager', 'view_team', enabled=False)
        self.assertEqual(self.seen(self.mgr_a),
                         self.names(self.l_tl_a1, self.l_tl_a2, self.l_mgr_a, self.l_queue))

    def test_05_employee_view_toggle_does_not_grant_edit(self):
        self.set_role('employee', 'view_team', enabled=True)
        self.assertEqual(self.seen(self.emp_a1), self.names(self.l_a1, self.l_a2))
        self.assertFalse(self.can(self.emp_a1, self.l_a2, 'write'))
        self.assertFalse(self.can(self.emp_a1, self.l_a2, 'unlink'))
        self.set_role('employee', 'view_leaders', enabled=True)
        self.assertIn('L tl_a1', self.seen(self.emp_a1))

    # =================================================================== 5-9 levels, inheritance
    def test_06_team_override(self):
        self.set_role('leader', 'delete', enabled=True, reason='approved by management')
        self.override('team', 'delete', False, role='leader', team=self.team_a1)       # deny in A1
        self.assertFalse(self.can(self.tl_a1, self.l_a1, 'unlink'))
        self.l_a3.write({'user_id': self.emp_a3.id})
        self.assertTrue(self.can(self.tl_a2, self.l_a3, 'unlink'))                    # A2 inherits

    def test_07_team_override_enables_configurable_permission(self):
        self.assertFalse(self.can(self.tl_a1, self.l_a1, 'unlink'))
        self.override('team', 'delete', True, role='leader', team=self.team_a1)       # allowed: overridable
        self.assertTrue(self.can(self.tl_a1, self.l_a1, 'unlink'))
        self.assertFalse(self.can(self.tl_a2, self.l_a3, 'unlink'))                   # other team unchanged

    def test_08_user_override_and_summary(self):
        self.override('user', 'archive', True, user=self.emp_a1)
        self.assertTrue(self.can(self.emp_a1, self.l_a1, 'action_archive'))
        self.assertFalse(self.can(self.emp_a2, self.l_a2, 'action_archive'))          # only the exception
        self.override('user', 'create', False, user=self.emp_a2)
        with self.assertRaises(AccessError):
            self.env['crm.lead'].with_user(self.emp_a2).create({'name': 'x'})
        resolver = Resolver(self.env)
        eff = resolver.resolve('employee', 'archive', self.emp_a1.id, self.team_a1.id)
        self.assertEqual((eff['enabled'], eff['source']), (True, 'user'))             # source is reported
        self.assertEqual(resolver.resolve('employee', 'archive', self.emp_a2.id)['source'], 'role')

    def test_09_explicit_deny_is_final_and_locked_roles_stay_locked(self):
        self.override('team', 'archive', False, role='employee', team=self.team_a1)
        self.override('user', 'archive', True, user=self.emp_a1)                      # cannot undo a team deny
        eff = Resolver(self.env).resolve('employee', 'archive', self.emp_a1.id, self.team_a1.id)
        self.assertFalse(eff['enabled'])
        self.assertIn('ignored', eff['note'])
        self.assertFalse(self.can(self.emp_a1, self.l_a1, 'action_archive'))
        with self.assertRaises(ValidationError):                                       # 'delete' is locked for employees
            self.override('user', 'delete', True, user=self.emp_a1)
        with self.assertRaises(ValidationError):                                       # reassign is locked too
            self.override('team', 'reassign', True, role='employee', team=self.team_a1)

    def test_10_scope_limits(self):
        with self.assertRaises(ValidationError):                                       # irrelevant scope for the role
            self.role('employee', 'edit').write({'scope_id': self.env.ref('xammer_crm_hierarchy.scope_managed_teams').id})
        with self.assertRaises(ValidationError):                                       # wider than the ceiling
            self.override('user', 'view_team', True, user=self.emp_a1, scope='all_teams')
        with self.assertRaises(ValidationError):                                       # major change needs a reason
            self.role('leader', 'delete').write({'enabled': True})
        self.override('user', 'view_team', True, user=self.emp_a1, scope='own_team')   # inside the ceiling
        self.assertEqual(self.seen(self.emp_a1), self.names(self.l_a1, self.l_a2))

    # =================================================================== 9-10 escalation, immediacy
    def test_11_no_privilege_escalation(self):
        Perm = self.env['xammer.crm.permission']
        for user in (self.emp_a1, self.tl_a1, self.mgr_a):
            with self.assertRaises(AccessError):
                Perm.with_user(user).search([]).write({'enabled': True})
            with self.assertRaises(AccessError):
                Perm.with_user(user).create({'level': 'user', 'user_id': user.id, 'code': 'delete'})
        with self.assertRaises(ValidationError):                                       # nobody edits their own permissions
            Perm.with_user(self.crm_admin).create({'level': 'user', 'user_id': self.crm_admin.id, 'code': 'edit'})
        with self.assertRaises(ValidationError):                                       # not for unrestricted users
            self.override('user', 'edit', True, user=self.head)
        with self.assertRaises(AccessError):
            self.env['xammer.crm.access.grant'].with_user(self.emp_a1).create({'grantee_id': self.emp_a1.id, 'op': 'read', 'kind': 'org'})
        grants = self.env['xammer.crm.access.grant'].with_user(self.emp_a1).search([])
        self.assertEqual(grants.grantee_id, self.emp_a1)                               # only their own grants

    def test_12_changes_apply_immediately(self):
        self.assertIn('L emp_a2', self.seen(self.tl_a1))
        self.role('leader', 'view_team').write({'enabled': False})
        self.apply()                                                                   # end of the request
        self.assertNotIn('L emp_a2', self.seen(self.tl_a1))
        self.role('leader', 'view_team').write({'enabled': True})
        self.apply()
        self.assertIn('L emp_a2', self.seen(self.tl_a1))

    # =================================================================== 11 hierarchy changes
    def test_13_team_and_manager_changes(self):
        # leads without a team: access then depends only on who owns them
        (self.l_a1 | self.l_a2 | self.l_a5).write({'team_id': False})
        self.apply()
        self.assertIn('L emp_a1', self.seen(self.tl_a1))
        member = self.env['crm.team.member'].search([('user_id', '=', self.emp_a1.id)])
        member.write({'crm_team_id': self.team_b.id})                                  # employee moves team
        self.apply()
        self.assertNotIn('L emp_a1', self.seen(self.tl_a1))                            # old team revoked
        self.assertNotIn('L emp_a1', self.seen(self.mgr_a))
        self.assertIn('L emp_a1', self.seen(self.tl_b))                                # new team granted
        self.assertIn('L emp_a1', self.seen(self.mgr_b))
        self.team_a1.write({'user_id': self.tl_a2.id})                                 # Team Leader changes
        self.apply()
        self.assertNotIn('L emp_a2', self.seen(self.tl_a1))
        self.assertIn('L emp_a2', self.seen(self.tl_a2))
        self.team_a3.write({'sales_manager_id': self.mgr_b.id})                        # Manager changes
        self.apply()
        self.assertNotIn('L emp_a5', self.seen(self.mgr_a))
        self.assertIn('L emp_a5', self.seen(self.mgr_b))
        with self.assertRaises(ValidationError):                                       # circular reporting
            self.env['crm.team'].create({'name': 'C', 'user_id': self.mgr_b.id, 'sales_manager_id': self.tl_b.id})

    # =================================================================== 12 RPC
    def test_14_direct_rpc(self):
        Lead = self.env['crm.lead'].with_user(self.emp_a1)
        rows = Lead.search_read([('id', 'in', self.all_leads.ids)], ['name'])
        self.assertEqual({r['name'] for r in rows}, self.names(self.l_a1))
        with self.assertRaises(AccessError):
            self.l_a2.with_user(self.emp_a1).read(['name'])
        with self.assertRaises(AccessError):
            self.l_a2.with_user(self.emp_a1).write({'name': 'hacked'})
        groups = Lead._read_group([('id', 'in', self.all_leads.ids)], [], ['expected_revenue:sum'])
        self.assertEqual(groups[0][0], 100)                                            # reporting follows the rules
        with self.assertRaises(AccessError):
            self.l_a2.with_user(self.emp_a1).copy()

    # =================================================================== 13 dashboards
    def test_15_dashboard_methods_respect_access(self):
        Lead = self.env['crm.lead']
        top = Lead.with_user(self.emp_a1).get_top_sp_revenue('year')['top_revenue']
        self.assertEqual({row[3] for row in top}, self.names(self.l_a1))
        top_tl = Lead.with_user(self.tl_a1).get_top_sp_revenue('year')['top_revenue']
        self.assertEqual({row[3] for row in top_tl}, self.names(self.l_a1, self.l_a2, self.l_tl_a1))
        pie = Lead.with_user(self.emp_a1).total_revenue_by_sales('year')
        self.assertEqual(sum(pie[0]), 100)
        self.assertEqual(sum(Lead.with_user(self.mgr_a).total_revenue_by_sales('year')[0]),
                         100 + 200 + 300 + 500 + 1000 + 1100 + 2000)
        todo = self.env.ref('mail.mail_activity_data_todo')
        model = self.env['ir.model']._get('crm.lead')
        for lead in (self.l_a1, self.l_a2):
            self.env['mail.activity'].create({
                'res_model_id': model.id, 'res_id': lead.id, 'activity_type_id': todo.id,
                'user_id': self.emp_a1.id, 'date_deadline': fields.Date.today(), 'summary': lead.name})
        events = Lead.with_user(self.emp_a1).get_upcoming_events()['event']
        self.assertEqual({e[3] for e in events}, {'L emp_a1'})                         # not the lead they cannot see
        recent = Lead.with_user(self.emp_a1).get_recent_activities({})['activities']
        self.assertEqual({a[3] for a in recent}, {'L emp_a1'})

    # =================================================================== 14 import / export
    def test_16_import_and_export_follow_access(self):
        self.emp_a1.group_ids = [Command.link(self.env.ref('base.group_allow_export').id)]
        Lead = self.env['crm.lead'].with_user(self.emp_a1)
        with self.assertRaises(AccessError):
            self.l_a2.with_user(self.emp_a1).export_data(['name'])
        mine = Lead.search([('id', 'in', self.all_leads.ids)]).export_data(['name'])
        self.assertEqual([r[0] for r in mine['datas']], ['L emp_a1'])
        self.env['ir.model.data'].create({'module': '__export__', 'name': 'lead_a2_x',
                                          'model': 'crm.lead', 'res_id': self.l_a2.id})
        Lead.load(['id', 'name'], [['__export__.lead_a2_x', 'imported']])
        self.assertEqual(self.l_a2.name, 'L emp_a2')                                    # the import changed nothing

    # =================================================================== 15 administrators
    def test_17_administrators_keep_full_access(self):
        self.assertEqual(self.seen(self.crm_admin), self.names(*self.all_leads))
        self.assertTrue(self.can(self.crm_admin, self.l_b1, 'write'))
        self.assertEqual(self.seen(self.head), self.names(*self.all_leads))
        self.assertTrue(self.can(self.head, self.l_a5, 'write'))
        self.assertFalse(self.can(self.head, self.l_a1, 'unlink'))                     # deletion stays with admins
        admin = self.env.ref('base.user_admin')
        self.assertTrue(self.can(admin, self.l_mgr_b, 'unlink'))
        self.assertTrue(self.can(self.crm_admin, self.l_b1, 'unlink'))
        self.l_a1.sudo().unlink()                                                      # superuser

    # =================================================================== workflows kept working
    def test_18_lost_won_archive_restore(self):
        reason = self.env['crm.lost.reason'].create({'name': 'test'})
        lead = self.l_a1.with_user(self.emp_a1)
        lead.action_set_lost(lost_reason_id=reason.id)                # pipeline work: needs "edit" only
        self.assertFalse(self.l_a1.active)
        lead.action_restore()                                         # back into the pipeline
        self.assertTrue(self.l_a1.active)
        with self.assertRaises(AccessError):                          # archiving a record is separate
            lead.action_archive()
        self.set_role('employee', 'archive', enabled=True)
        lead.action_archive()
        with self.assertRaises(AccessError):                          # and restoring is separate again
            lead.action_unarchive()
        self.set_role('employee', 'restore', enabled=True)
        lead.action_unarchive()
        self.assertTrue(self.l_a1.active)
        self.set_role('employee', 'edit', enabled=False)              # no edit: cannot mark lost
        with self.assertRaises(AccessError):
            lead.action_set_lost(lost_reason_id=reason.id)

    def test_19_archived_user_cannot_receive_leads(self):
        old = self._user('emp_old', 'sales_team.group_sale_salesman')
        old.active = False
        with self.assertRaises(UserError):
            self.l_a1.with_user(self.tl_a1).write({'user_id': old.id})

    def test_20_history_audit_and_reset(self):
        self.l_a1.with_user(self.tl_a1).with_context(xammer_transfer_reason='cover').write({'user_id': self.emp_a2.id})
        history = self.env['crm.lead.owner.history'].search([('lead_id', '=', self.l_a1.id)])
        self.assertEqual((history.previous_user_id, history.new_user_id, history.changed_by_role),
                         (self.emp_a1, self.emp_a2, 'leader'))
        audit = self.env['crm.lead.audit.log'].search([('lead_id', '=', self.l_a1.id), ('operation', '=', 'reassign')], limit=1)
        self.assertTrue(audit.manager_override)
        with self.assertRaises(AccessError):
            audit.with_user(self.crm_admin).write({'new_value': 'x'})
        # configuration history, then resets
        rec = self.role('leader', 'edit')
        rec.write({'enabled': False})
        log = self.env['xammer.crm.permission.history'].search([('code', '=', 'edit'), ('action', '=', 'write')])
        self.assertEqual((log.previous_value, log.new_value), ('Allowed / Own team', 'Disabled'))
        rec.action_reset()
        self.assertTrue(rec.enabled)
        team_override = self.override('team', 'archive', False, role='leader', team=self.team_a1)
        team_override.action_reset()
        self.assertFalse(team_override.exists())
        self.assertTrue(self.env['xammer.crm.permission.history'].search([('action', '=', 'reset')]))
