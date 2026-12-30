# -*- coding: utf-8 -*-
"""Effective access, materialised.

Odoo caches the evaluated domain of every record rule per user, so a rule cannot safely
depend on mutable data of the user. Instead the effective permissions are computed here
(`rebuild_all`) and stored as grants. Record rules then only compare `user.id` with the
grants, which keeps them cache-safe and makes configuration changes effective at once:
the rebuild is queued at the first change and runs just before the transaction commits.
"""
from odoo import api, fields, models

from . import catalog


class Resolver:
    """Resolves the effective permission for (role, permission, user, team)."""

    def __init__(self, env):
        env = env(su=True)
        scopes = env['xammer.crm.scope'].search([], order='rank')
        self.scope_rank = {s.code: s.rank for s in scopes}
        self.scopes_sorted = [(s.rank, s.code) for s in scopes]
        self.role, self.team, self.user = {}, {}, {}
        for perm in env['xammer.crm.permission'].search([]):
            if perm.level == 'role':
                self.role[(perm.role, perm.code)] = perm
            elif perm.level == 'team':
                self.team[(perm.team_id.id, perm.role, perm.code)] = perm
            else:
                self.user[(perm.user_id.id, perm.code)] = perm

    def _clamp(self, rank):
        best = None
        for scope_rank, code in self.scopes_sorted:
            if scope_rank <= rank:
                best = code
        return best

    @staticmethod
    def _result(enabled, scope, source, note='', denied=False):
        return {'enabled': enabled, 'scope': scope, 'source': source, 'note': note, 'denied': denied}

    def resolve(self, role, code, user_id, team_id=None):
        """Precedence: role default < team override < user exception.

        * A role permission that is disabled and not "overridable" is locked: nobody below can enable it.
        * An explicit deny at any level is final: lower levels cannot re-enable it.
        * Overrides can never exceed the role's maximum scope.
        """
        base = self.role.get((role, code))
        if not base:
            return self._result(False, None, 'role', 'No role default configured')
        scope = base.scope_id.code if base.scope_id else None
        if not base.enabled and not base.allow_grants:
            return self._result(False, None, 'role', 'Disabled by the role policy (locked)')
        ceiling = max(base.max_scope_id.rank if base.max_scope_id else 0,
                      base.scope_id.rank if base.scope_id else 0)
        enabled, source, denied, notes = base.enabled, 'role', False, []
        chain = []
        if team_id and (team_id, role, code) in self.team:
            chain.append(('team', self.team[(team_id, role, code)]))
        if (user_id, code) in self.user:
            chain.append(('user', self.user[(user_id, code)]))
        for level, override in chain:
            if not override.enabled:
                enabled, denied, source = False, True, level
                notes.append('denied by %s override' % level)
                continue
            if denied:
                notes.append('%s allow ignored: denied at a higher level' % level)
                continue
            enabled, source = True, level
            if override.scope_id:
                scope = self._clamp(min(override.scope_id.rank, ceiling))
        return self._result(enabled, scope if enabled else None, source, '; '.join(notes), denied)


class XammerCrmAccessGrant(models.Model):
    _name = 'xammer.crm.access.grant'
    _description = 'CRM Effective Access Grant'
    _order = 'grantee_id, op, kind'

    grantee_id = fields.Many2one('res.users', required=True, index=True, ondelete='cascade')
    op = fields.Selection([(op, op) for op in catalog.GRANT_OPS], required=True, index=True)
    kind = fields.Selection([
        ('owner', 'Leads of an owner'),
        ('owned', 'Assigned leads of a team'),
        ('unassigned', 'Unassigned leads of a team'),
        ('org', 'Whole company'),
    ], required=True)
    owner_id = fields.Many2one('res.users', index=True, ondelete='cascade')
    team_id = fields.Many2one('crm.team', index=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', index=True, ondelete='cascade')

    # ------------------------------------------------------------------
    # Rebuild scheduling
    # ------------------------------------------------------------------
    @api.model
    def _schedule_rebuild(self):
        if self.env.context.get('install_mode') or not self.env.registry.ready:
            return  # module loading: data/permission_defaults.xml rebuilds once at the end
        cr = self.env.cr
        if cr.precommit.data.get('xammer_grant_rebuild'):
            return
        cr.precommit.data['xammer_grant_rebuild'] = True
        env = self.env

        def run():
            if cr.precommit.data.pop('xammer_grant_rebuild', None):
                env['xammer.crm.access.grant'].sudo().rebuild_all()
        cr.precommit.add(run)

    @api.model
    def _run_pending_rebuild(self):
        """Apply a queued rebuild now, so access checks never use stale grants, even inside
        the transaction that changed the configuration or the hierarchy."""
        data = self.env.cr.precommit.data
        if data.get('xammer_grant_rebuild') and not data.get('xammer_rebuilding'):
            data['xammer_rebuilding'] = True
            try:
                data.pop('xammer_grant_rebuild', None)
                self.sudo().rebuild_all()
            finally:
                data.pop('xammer_rebuilding', None)

    # ------------------------------------------------------------------
    @api.model
    def rebuild_all(self):
        self = self.sudo()
        self.env.cr.precommit.data.pop('xammer_grant_rebuild', None)
        self.env.flush_all()
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s)", [727001])
        resolver = Resolver(self.env)
        teams = {}
        for team in self.env['crm.team'].search([]):
            teams[team.id] = {
                'leader': team.user_id.id,
                'manager': team.sales_manager_id.id,
                'members': set(team.crm_team_member_ids.filtered('active').user_id.ids),
            }
        companies = self.env['res.company'].search([]).ids
        vals = []
        for user in self.env['res.users'].search([('share', '=', False)]):
            role = user._xammer_config_role()
            if role:
                vals.extend(self._grants_for_user(user.id, role, resolver, teams, companies))
        self.search([]).unlink()
        if vals:
            self.create(vals)
        return True

    # ------------------------------------------------------------------
    @api.model
    def _grants_for_user(self, uid, role, resolver, teams, companies):
        led = {t for t, d in teams.items() if d['leader'] == uid}
        member = {t for t, d in teams.items() if uid in d['members']}
        managed = {t for t, d in teams.items() if d['manager'] == uid}
        all_teams = set(teams)

        def scope_teams(scope):
            return {
                'own': member | led,
                'own_team': member | led,
                'direct_subordinates': led | managed,
                'managed_teams': managed,
                'all_subordinates': led | managed,
                'all_teams': all_teams,
                'organization': all_teams,
            }.get(scope, set())

        def team_people(team_id):
            d = teams[team_id]
            return d['members'] | ({d['leader']} if d['leader'] else set())

        def subordinates(scope, team_id):
            d = teams[team_id]
            if scope == 'own_team':
                return team_people(team_id)
            if scope == 'direct_subordinates':
                owners = set()
                if team_id in led:
                    owners |= d['members']
                if team_id in managed:
                    owners |= {d['leader']} if d['leader'] else d['members']
                return owners
            if scope in ('managed_teams', 'all_subordinates'):
                return team_people(team_id)
            if scope in ('all_teams', 'organization'):
                return team_people(team_id) | ({d['manager']} if d['manager'] else set())
            return set()

        want = {op: {'owner': set(), 'owned': set(), 'unassigned': set(), 'org': False}
                for op in catalog.GRANT_OPS}
        for code, _label, op in catalog.PERMISSIONS:
            slot = want[op]
            # 1. Not tied to a team: own leads, own-scope claims and company-wide scope
            #    A team that explicitly denies the permission also removes it from its own members' leads.
            effs = [resolver.resolve(role, code, uid, None)] + [
                resolver.resolve(role, code, uid, t) for t in (member | led)]
            enabled_effs = [e for e in effs if e['enabled']]
            top = enabled_effs[0] if enabled_effs and not any(e['denied'] for e in effs) else None
            if top:
                if code == 'view_own' or code in ('create', 'edit', 'delete', 'archive', 'restore',
                                                  'assign', 'reassign'):
                    slot['owner'].add(uid)
                if code in ('create', 'assign'):
                    slot['unassigned'] |= member | led      # unassigned leads of the user's own teams
                if top['scope'] == 'organization':
                    slot['org'] = True
            # 2. Team relations, resolved per team so that team overrides apply
            for team_id, data in teams.items():
                eff = resolver.resolve(role, code, uid, team_id)
                if not eff['enabled'] or not eff['scope'] or eff['scope'] == 'own':
                    continue
                if team_id not in scope_teams(eff['scope']):
                    continue
                if code == 'view_team':
                    slot['owner'] |= data['members']
                    slot['owned'].add(team_id)
                elif code == 'view_leaders':
                    slot['owner'] |= {data['leader']} if data['leader'] else set()
                elif code == 'view_managers':
                    slot['owner'] |= {data['manager']} if data['manager'] else set()
                elif code == 'view_other_teams':
                    slot['owner'] |= subordinates(eff['scope'], team_id)
                    slot['owned'].add(team_id)
                elif code == 'view_unassigned':
                    slot['unassigned'].add(team_id)
                else:       # create, edit, delete, archive, restore, assign, reassign
                    slot['owner'] |= subordinates(eff['scope'], team_id)
                    slot['owned'].add(team_id)
                    slot['unassigned'].add(team_id)

        # A user can only act on what they can see: every other operation is limited to the read set.
        read = want['read']
        for op, slot in want.items():
            if op == 'read':
                continue
            slot['org'] = slot['org'] and read['org']
            if not read['org']:
                slot['owner'] &= read['owner']
                slot['owned'] &= read['owned']
                slot['unassigned'] &= read['unassigned']

        vals = []
        for op, slot in want.items():
            base = {'grantee_id': uid, 'op': op}
            vals += [dict(base, kind='owner', owner_id=o) for o in slot['owner'] if o]
            vals += [dict(base, kind='owned', team_id=t) for t in slot['owned']]
            vals += [dict(base, kind='unassigned', team_id=t) for t in slot['unassigned']]
            if slot['org']:
                vals += [dict(base, kind='org', company_id=c) for c in companies]
        return vals


class ResUsersGrants(models.Model):
    _inherit = 'res.users'

    xammer_grant_owner_ids = fields.One2many('xammer.crm.access.grant', 'owner_id', readonly=True)


class CrmTeamGrants(models.Model):
    _inherit = 'crm.team'

    xammer_grant_team_ids = fields.One2many('xammer.crm.access.grant', 'team_id', readonly=True)


class ResCompanyGrants(models.Model):
    _inherit = 'res.company'

    xammer_grant_org_ids = fields.One2many('xammer.crm.access.grant', 'company_id', readonly=True)
