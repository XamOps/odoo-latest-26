# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from . import catalog


class XammerCrmScope(models.Model):
    _name = 'xammer.crm.scope'
    _description = 'CRM Permission Scope'
    _order = 'rank'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    rank = fields.Integer(required=True, help="A higher rank is a wider scope.")


class XammerCrmPermission(models.Model):
    """One configured permission. Three levels share this model:

    * role: the default for every user of a role (always present, loaded from data);
    * team: an override for one role inside one team (only exists when overridden);
    * user: an exception for one user (only exists when overridden).
    No record at team/user level means "inherit".
    """
    _name = 'xammer.crm.permission'
    _description = 'CRM Permission Setting'
    _order = 'level, role, team_id, user_id, code'
    _rec_name = 'code'

    level = fields.Selection([
        ('role', 'Role default'), ('team', 'Team override'), ('user', 'User exception'),
    ], required=True, default='role', index=True)
    role = fields.Selection(catalog.ROLES, index=True)
    team_id = fields.Many2one('crm.team', ondelete='cascade', index=True)
    user_id = fields.Many2one('res.users', ondelete='cascade', index=True, domain=[('share', '=', False)])
    code = fields.Selection(catalog.PERMISSION_SELECTION, string='Permission', required=True)
    enabled = fields.Boolean(default=True, help="At team and user level, unchecked means an explicit DENY.")
    scope_id = fields.Many2one('xammer.crm.scope', string='Scope')
    max_scope_id = fields.Many2one(
        'xammer.crm.scope', string='Maximum Scope',
        help="Widest scope that team or user overrides may grant. Defaults to the scope.")
    allow_grants = fields.Boolean(
        string='Overrides May Grant',
        help="Role level only. When off, a disabled permission is locked: teams and users cannot enable it.")
    reason = fields.Text(string='Justification',
                         help="Required when enabling a major permission (deletion, all teams, entire organization).")

    # Factory defaults, used by "Reset to defaults" (role level only)
    default_enabled = fields.Boolean(readonly=True)
    default_scope_id = fields.Many2one('xammer.crm.scope', readonly=True)
    default_max_scope_id = fields.Many2one('xammer.crm.scope', readonly=True)
    default_allow_grants = fields.Boolean(readonly=True)

    allowed_scope_ids = fields.Many2many('xammer.crm.scope', compute='_compute_allowed_scope_ids')
    user_role = fields.Char(compute='_compute_allowed_scope_ids', string='User Role')
    has_scope = fields.Boolean(compute='_compute_allowed_scope_ids')

    # ------------------------------------------------------------------
    @api.depends('role', 'code', 'user_id', 'level')
    def _compute_allowed_scope_ids(self):
        scopes = {s.code: s for s in self.env['xammer.crm.scope'].sudo().search([])}
        for rec in self:
            role = rec.role
            if rec.level == 'user' and rec.user_id:
                role = rec.user_id.sudo()._xammer_config_role()
            codes = catalog.allowed_scopes(role, rec.code) if rec.code else []
            rec.allowed_scope_ids = [(6, 0, [scopes[c].id for c in codes if c in scopes])]
            rec.user_role = dict(catalog.ROLES).get(role, '')
            rec.has_scope = bool(codes)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    @api.constrains('level', 'role', 'team_id', 'user_id', 'code')
    def _check_target_and_unique(self):
        for rec in self:
            if rec.level == 'role' and (not rec.role or rec.team_id or rec.user_id):
                raise ValidationError(_("A role default needs a role and no team or user."))
            if rec.level == 'team' and (not rec.team_id or not rec.role or rec.user_id):
                raise ValidationError(_("A team override needs a team and a role."))
            if rec.level == 'user' and (not rec.user_id or rec.team_id):
                raise ValidationError(_("An individual exception needs a user."))
            if rec.level == 'user' and not rec.user_id.sudo()._xammer_config_role():
                raise ValidationError(_(
                    "%s is not an Employee, Team Leader or Sales Manager, so lead permissions "
                    "cannot be configured for this user.", rec.user_id.name))
            same = self.search_count([
                ('level', '=', rec.level), ('role', '=', rec.role), ('team_id', '=', rec.team_id.id),
                ('user_id', '=', rec.user_id.id), ('code', '=', rec.code)])
            if same > 1:
                raise ValidationError(_("This permission is already configured here. Edit the existing line."))

    @api.constrains('scope_id', 'max_scope_id', 'code', 'role', 'user_id')
    def _check_scope(self):
        for rec in self:
            allowed = rec.allowed_scope_ids
            for scope in (rec.scope_id | rec.max_scope_id):
                if scope not in allowed:
                    raise ValidationError(_(
                        "Scope '%(scope)s' is not available for '%(perm)s'.",
                        scope=scope.name, perm=dict(catalog.PERMISSION_SELECTION)[rec.code]))
            if rec.scope_id and rec.max_scope_id and rec.scope_id.rank > rec.max_scope_id.rank:
                raise ValidationError(_("The scope cannot be wider than the maximum scope."))

    @api.constrains('level', 'enabled', 'scope_id', 'role', 'team_id', 'user_id', 'code')
    def _check_override_policy(self):
        """A lower level can never grant more than the role policy authorises."""
        if self.env.context.get('xammer_skip_policy_check'):
            return
        base = {(r.role, r.code): r for r in self.search([('level', '=', 'role')])}
        for rec in self.filtered(lambda r: r.level != 'role' and r.enabled):
            role = rec.role if rec.level == 'team' else rec.user_id.sudo()._xammer_config_role()
            role_rec = base.get((role, rec.code))
            if not role_rec or (not role_rec.enabled and not role_rec.allow_grants):
                raise ValidationError(_(
                    "'%(perm)s' is locked by the role policy for this role. Only a role-level "
                    "setting can change that.", perm=dict(catalog.PERMISSION_SELECTION)[rec.code]))
            ceiling = (role_rec.max_scope_id or role_rec.scope_id).rank
            if rec.scope_id and rec.scope_id.rank > ceiling:
                raise ValidationError(_(
                    "The scope '%(scope)s' is wider than the maximum the role policy allows.",
                    scope=rec.scope_id.name))

    @api.constrains('level', 'user_id')
    def _check_not_self(self):
        if self.env.su or self.env.user.has_group('base.group_system'):
            return
        for rec in self.filtered(lambda r: r.level == 'user'):
            if rec.user_id == self.env.user:
                raise ValidationError(_("You cannot change your own permissions."))

    @api.constrains('enabled', 'scope_id', 'code', 'reason')
    def _check_major_reason(self):
        if self.env.context.get('install_mode') or self.env.context.get('xammer_reset'):
            return
        for rec in self:
            if catalog.is_major(rec.code, rec.scope_id.code, rec.enabled) and not (rec.reason or '').strip():
                raise ValidationError(_(
                    "'%s' is a major permission. Please enter a justification before enabling it.",
                    dict(catalog.PERMISSION_SELECTION)[rec.code]))

    # ------------------------------------------------------------------
    # Change history and propagation
    # ------------------------------------------------------------------
    def _state_text(self):
        self.ensure_one()
        if not self.enabled:
            return 'Denied' if self.level != 'role' else 'Disabled'
        return 'Allowed' + (' / ' + self.scope_id.name if self.scope_id else '')

    def _log(self, action, previous=None, new=None):
        vals = []
        for rec in self:
            vals.append({
                'action': action,
                'level': rec.level, 'role': rec.role,
                'team_id': rec.team_id.id, 'target_user_id': rec.user_id.id,
                'code': rec.code,
                'previous_value': previous.get(rec.id) if previous else '',
                'new_value': new.get(rec.id) if new else '',
                'changed_by_id': self.env.uid,
                'reason': rec.reason,
            })
        if vals:
            self.env['xammer.crm.permission.history'].sudo().create(vals)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._log('create', new={r.id: r._state_text() for r in records})
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return records

    def write(self, vals):
        before = {r.id: r._state_text() for r in self}
        result = super().write(vals)
        after = {r.id: r._state_text() for r in self}
        changed = self.filtered(lambda r: before[r.id] != after[r.id] or
                                {'allow_grants', 'max_scope_id'} & set(vals))
        changed._log('write', before, after)
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result

    def unlink(self):
        if self.filtered(lambda r: r.level == 'role') and not self.env.su:
            raise AccessError(_("Role defaults cannot be deleted. Use 'Reset to defaults' instead."))
        self._log('reset', previous={r.id: r._state_text() for r in self})
        result = super().unlink()
        self.env['xammer.crm.access.grant']._schedule_rebuild()
        return result

    # ------------------------------------------------------------------
    def action_reset(self):
        """Role level: back to the factory default. Team/user level: back to inherited."""
        roles = self.filtered(lambda r: r.level == 'role')
        for rec in roles.with_context(xammer_reset=True):
            rec.write({
                'enabled': rec.default_enabled,
                'scope_id': rec.default_scope_id.id,
                'max_scope_id': rec.default_max_scope_id.id,
                'allow_grants': rec.default_allow_grants,
                'reason': False,
            })
        (self - roles).unlink()
        return True

    @api.model
    def action_reset_role(self, role):
        """Reset every permission of a role to its factory default."""
        self.search([('level', '=', 'role'), ('role', '=', role)]).action_reset()

    def action_reset_team(self, team):
        self.search([('level', '=', 'team'), ('team_id', '=', team.id)]).unlink()

    def action_reset_user(self, user):
        self.search([('level', '=', 'user'), ('user_id', '=', user.id)]).unlink()


class XammerCrmPermissionHistory(models.Model):
    _name = 'xammer.crm.permission.history'
    _inherit = ['xammer.audit.protected']
    _description = 'CRM Permission Change History'
    _order = 'date desc, id desc'

    date = fields.Datetime(default=fields.Datetime.now, readonly=True, index=True)
    action = fields.Selection([
        ('create', 'Created'), ('write', 'Changed'), ('reset', 'Reset to inherited')],
        readonly=True)
    level = fields.Selection([('role', 'Role default'), ('team', 'Team override'), ('user', 'User exception')],
                             readonly=True)
    role = fields.Selection(catalog.ROLES, readonly=True)
    team_id = fields.Many2one('crm.team', readonly=True, ondelete='set null')
    target_user_id = fields.Many2one('res.users', string='User', readonly=True, ondelete='set null')
    code = fields.Selection(catalog.PERMISSION_SELECTION, string='Permission', readonly=True)
    previous_value = fields.Char(readonly=True)
    new_value = fields.Char(readonly=True)
    changed_by_id = fields.Many2one('res.users', string='Changed By', readonly=True)
    reason = fields.Text(readonly=True)
