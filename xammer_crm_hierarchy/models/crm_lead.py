# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, _, api, models
from odoo.exceptions import AccessError, UserError


GROUP_ALL = 'sales_team.group_sale_salesman_all_leads'
GROUP_CRM_ADMIN = 'sales_team.group_sale_manager'

# Fields written to the audit log (server side: ORM, RPC, imports and API all go through write()).
AUDITED_FIELDS = [
    'name', 'stage_id', 'expected_revenue', 'probability', 'partner_id', 'partner_name',
    'contact_name', 'email_from', 'phone', 'user_id', 'team_id', 'active', 'lost_reason_id',
]
OWNERSHIP_FIELDS = ('user_id', 'team_id')
# Fields handled by a dedicated permission (not "edit")
SPECIAL_FIELDS = {'active', 'user_id', 'team_id'}
# Technical writes made by Odoo itself while following or messaging, never an "edit" decision
TECHNICAL_PREFIXES = ('message_', 'activity_', 'rating_')
TECHNICAL_FIELDS = {'date_last_stage_update', 'write_date', 'write_uid'}

OP_LABEL = {
    'write': 'edit', 'unlink': 'delete', 'archive': 'archive', 'restore': 'restore',
    'assign': 'assign', 'reassign': 'reassign', 'read': 'view', 'create': 'create',
}


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # Whoever can read a lead can comment on it. Editing stays governed by the edit permission.
    _mail_post_access = 'read'

    # ------------------------------------------------------------------
    # Effective access (grants)
    # ------------------------------------------------------------------
    @api.model
    def _search(self, domain, *args, **kwargs):
        if not self.env.su:
            self.env['xammer.crm.access.grant']._run_pending_rebuild()
        return super()._search(domain, *args, **kwargs)

    def _check_access(self, operation):
        if not self.env.su:
            self.env['xammer.crm.access.grant']._run_pending_rebuild()
        return super()._check_access(operation)

    @api.model
    def _xammer_unrestricted(self):
        """Superuser, Head of Sales and CRM Administrators are not governed by the permission matrix."""
        return self.env.su or self.env.user.has_group(GROUP_ALL)

    @api.model
    def _xammer_grant_domain(self, uid, ops):
        """Leads on which the user holds one of `ops`. Mirrors the record rules in security.xml."""
        def grants(*extra):
            return [('grantee_id', '=', uid), ('op', 'in', ops)] + list(extra)
        return [
            '|', '|', '|',
            ('user_id', 'any', [('active', 'in', [True, False]),
                                ('xammer_grant_owner_ids', 'any', grants(('kind', '=', 'owner')))]),
            '&', ('user_id', '!=', False),
            ('team_id', 'any', [('xammer_grant_team_ids', 'any', grants(('kind', '=', 'owned')))]),
            '&', ('user_id', '=', False),
            ('team_id', 'any', [('xammer_grant_team_ids', 'any', grants(('kind', '=', 'unassigned')))]),
            ('company_id', 'any', [('xammer_grant_org_ids', 'any', grants())]),
        ]

    def _xammer_granted(self, op, strict=False):
        """Subset of `self` the current user may act on with `op`.

        Unrestricted users get everything, unless `strict` (used for deletion, which stays
        with CRM Administrators even for Head of Sales).
        """
        if not strict and self._xammer_unrestricted():
            return self
        domain = [('id', 'in', self.ids)] + self._xammer_grant_domain(self.env.uid, [op])
        return self.sudo().with_context(active_test=False).search(domain)

    def _xammer_target_ok(self, op, owner_id=None, team_id=None):
        """May the user hand a lead to this owner / team for `op`?"""
        grants = self.env['xammer.crm.access.grant'].sudo()
        base = [('grantee_id', '=', self.env.uid), ('op', '=', op)]
        if grants.search_count(base + [('kind', '=', 'org')]):
            return True
        if owner_id:
            return bool(grants.search_count(base + [('kind', '=', 'owner'), ('owner_id', '=', owner_id)]))
        if team_id:
            return bool(grants.search_count(base + [('kind', 'in', ['owned', 'unassigned']),
                                                    ('team_id', '=', team_id)]))
        return True

    @api.model
    def _xammer_check_new_owner(self, user_id):
        if user_id and not self.env['res.users'].sudo().browse(user_id).active:
            raise UserError(_("Leads cannot be assigned to an archived user."))

    def _xammer_deny(self, op, leads):
        raise AccessError(_(
            "You are not allowed to %(op)s lead(s): %(leads)s.",
            op=OP_LABEL.get(op, op), leads=', '.join(leads.mapped('display_name')[:5])))

    # ------------------------------------------------------------------
    # Fine-grained write permissions (the record rule only grants "some kind of write")
    # ------------------------------------------------------------------
    def _xammer_check_write(self, vals):
        if self._xammer_unrestricted():
            return
        keys = set(vals)
        needs = {}      # op -> leads

        if 'active' in keys:
            changing = self.filtered(lambda l: l.active != bool(vals['active']))
            # Marking a lead lost or won goes through archive/unarchive in core: that is pipeline
            # work (the "edit" permission), not archiving or restoring a record.
            if changing and self.env.context.get('xammer_pipeline_action'):
                needs['write'] = changing
            elif changing:
                needs['restore' if vals['active'] else 'archive'] = changing

        if 'user_id' in keys:
            new_user = vals['user_id'] or False
            self._xammer_check_new_owner(new_user)
            changing = self.filtered(lambda l: l.user_id.id != new_user)
            for lead_op, leads in (('assign', changing.filtered(lambda l: not l.user_id)),
                                   ('reassign', changing.filtered('user_id'))):
                if leads:
                    needs.setdefault(lead_op, self.browse())
                    needs[lead_op] |= leads
                    if new_user and not self._xammer_target_ok(lead_op, owner_id=new_user):
                        self._xammer_deny(lead_op, leads)

        if 'team_id' in keys:
            new_team = vals['team_id'] or False
            changing = self.filtered(lambda l: l.team_id.id != new_team)
            if changing:
                lead_op = 'reassign'
                needs.setdefault(lead_op, self.browse())
                needs[lead_op] |= changing
                if new_team and not self._xammer_target_ok(lead_op, team_id=new_team):
                    self._xammer_deny(lead_op, changing)

        edit_keys = [k for k in keys - SPECIAL_FIELDS
                     if k not in TECHNICAL_FIELDS and not k.startswith(TECHNICAL_PREFIXES)]
        if edit_keys:
            needs['write'] = self

        for op, leads in needs.items():
            denied = leads - leads._xammer_granted(op)
            if denied:
                self._xammer_deny(op, denied)

    # ------------------------------------------------------------------
    # Audit helpers
    # ------------------------------------------------------------------
    @api.model
    def _xammer_format_value(self, fname, value):
        field = self._fields[fname]
        if field.type == 'many2one':
            return value.display_name or ''
        if field.type == 'boolean':
            return str(bool(value))
        return '' if value in (False, None) else str(value)

    @api.model
    def _xammer_audit_log(self, entries):
        """Append entries to the audit log. Each entry: lead (record), operation, field_name,
        previous_value, new_value and optionally override/reason.

        The log is created with sudo because users have no create right on it. Only the values
        built here are written, and the requesting user and role are set from the real environment.
        """
        user = self.env.user
        role = user._xammer_hierarchy_role()
        reason = self.env.context.get('xammer_transfer_reason')
        vals_list = []
        for entry in entries:
            lead = entry['lead']
            vals_list.append({
                'lead_id': lead.id,
                'lead_name': lead.name,
                'team_id': lead.team_id.id,
                'operation': entry['operation'],
                'field_name': entry.get('field_name'),
                'previous_value': entry.get('previous_value'),
                'new_value': entry.get('new_value'),
                'user_id': user.id,
                'user_role': role,
                'manager_override': bool(entry.get('override')),
                'reason': reason,
            })
        if vals_list:
            self.env['crm.lead.audit.log'].sudo().create(vals_list)

    # ------------------------------------------------------------------
    # ORM overrides
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                self._xammer_check_new_owner(vals.get('user_id'))
        leads = super().create(vals_list)
        self._xammer_audit_log([{
            'lead': lead, 'operation': 'create', 'field_name': 'Lead',
            'new_value': lead.name,
        } for lead in leads])
        return leads

    def write(self, vals):
        self._xammer_check_write(vals)
        keys = set(AUDITED_FIELDS) & set(vals)
        if not keys:
            return super().write(vals)
        before = {lead.id: {f: lead[f] for f in AUDITED_FIELDS} for lead in self}
        result = super().write(vals)

        system_run = self.env.uid == SUPERUSER_ID
        entries, history = [], []
        reason = self.env.context.get('xammer_transfer_reason')
        role = self.env.user._xammer_hierarchy_role()
        for lead in self:
            old = before[lead.id]
            override = not system_run and bool(old['user_id']) and old['user_id'].id != self.env.uid
            for fname in AUDITED_FIELDS:
                if old[fname] == lead[fname]:
                    continue
                if system_run and fname == 'probability':
                    continue  # automated probability recomputation is not a user decision
                entries.append({
                    'lead': lead,
                    'operation': 'reassign' if fname in OWNERSHIP_FIELDS else 'write',
                    'field_name': self._fields[fname].get_description(self.env)['string'],
                    'previous_value': self._xammer_format_value(fname, old[fname]),
                    'new_value': self._xammer_format_value(fname, lead[fname]),
                    'override': override,
                })
            if old['user_id'] != lead.user_id or old['team_id'] != lead.team_id:
                history.append({
                    'lead_id': lead.id,
                    'lead_name': lead.name,
                    'previous_user_id': old['user_id'].id,
                    'new_user_id': lead.user_id.id,
                    'previous_team_id': old['team_id'].id,
                    'new_team_id': lead.team_id.id,
                    'changed_by_id': self.env.uid,
                    'changed_by_role': role,
                    'reason': reason,
                })
        self._xammer_audit_log(entries)
        if history:
            self.env['crm.lead.owner.history'].sudo().create(history)
        return result

    def action_set_lost(self, **additional_values):
        return super(CrmLead, self.with_context(xammer_pipeline_action=True)).action_set_lost(**additional_values)

    def action_set_won(self):
        return super(CrmLead, self.with_context(xammer_pipeline_action=True)).action_set_won()

    def action_restore(self):
        """Restoring a LOST lead (back into the pipeline) is pipeline work as well."""
        lost = self.filtered(lambda l: not l.active and l.probability == 0)
        if lost and lost != self:
            raise UserError(_("Restore lost leads separately from archived leads."))
        ctx = {'xammer_pipeline_action': True} if lost else {}
        return super(CrmLead, self.with_context(**ctx)).action_restore()

    def unlink(self):
        if not self.env.su and not self.env.user.has_group(GROUP_CRM_ADMIN):
            # Deletion follows the permission matrix, even for users who can see everything.
            denied = self - self._xammer_granted('unlink', strict=True)
            if denied:
                self._xammer_deny('unlink', denied)
        self._xammer_audit_log([{
            'lead': lead, 'operation': 'delete', 'field_name': 'Lead', 'previous_value': lead.name,
        } for lead in self])
        return super(CrmLead, self.with_context(xammer_deleting_lead=True)).unlink()
