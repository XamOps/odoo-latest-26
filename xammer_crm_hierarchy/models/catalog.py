# -*- coding: utf-8 -*-
"""Structure of the permission system (what can be configured).

The *values* (which role gets which permission, with which scope) are NOT here: they are
database records, loaded from data/permission_defaults.xml and editable by CRM Administrators.
"""

# Roles whose permissions are configurable. CRM Administrator / Super Administrator are
# unrestricted by design and Head of Sales keeps its existing "All Documents" behaviour.
ROLES = [
    ('employee', 'Employee'),
    ('leader', 'Team Leader'),
    ('manager', 'Sales Manager'),
]

# code, label, operation used by the access grants
PERMISSIONS = [
    ('view_own', 'View own leads', 'read'),
    ('view_team', "View team members' leads", 'read'),
    ('view_leaders', "View Team Leaders' leads", 'read'),
    ('view_managers', "View Managers' leads", 'read'),
    ('view_other_teams', "View other teams' leads", 'read'),
    ('view_unassigned', 'View unassigned team leads', 'read'),
    ('create', 'Create leads', 'create'),
    ('edit', 'Edit leads', 'write'),
    ('delete', 'Delete leads', 'unlink'),
    ('archive', 'Archive leads', 'archive'),
    ('restore', 'Restore leads', 'restore'),
    ('assign', 'Assign leads', 'assign'),
    ('reassign', 'Reassign leads', 'reassign'),
]
PERMISSION_SELECTION = [(code, label) for code, label, _op in PERMISSIONS]
PERMISSION_OP = {code: op for code, _label, op in PERMISSIONS}
PERMISSION_LABEL = dict(PERMISSION_SELECTION)

# Operations stored in the access grants. 'write' rules also cover the fine-grained
# write operations, which are then told apart in Python (see crm.lead._xammer_check_write).
GRANT_OPS = ['read', 'create', 'write', 'unlink', 'archive', 'restore', 'assign', 'reassign']
WRITE_RULE_OPS = ['write', 'archive', 'restore', 'assign', 'reassign']

# code, name, rank (a higher rank is a wider scope)
SCOPES = [
    ('own', 'Own records', 0),
    ('own_team', 'Own team', 10),
    ('direct_subordinates', 'Direct subordinates', 20),
    ('managed_teams', 'Managed teams', 30),
    ('all_subordinates', 'All subordinate employees', 40),
    ('all_teams', 'All teams', 50),
    ('organization', 'Entire organization', 60),
]
SCOPE_NAME = {code: name for code, name, _rank in SCOPES}

_SCOPES_BY_ROLE = {
    'employee': ['own', 'own_team'],
    'leader': ['own', 'own_team', 'direct_subordinates'],
    'manager': ['own', 'direct_subordinates', 'managed_teams', 'all_subordinates'],
}
_RELATION_CODES = ('view_team', 'view_leaders', 'view_managers', 'view_unassigned')


def allowed_scopes(role, code):
    """Scope codes that make sense for this role and permission ([] = no scope setting)."""
    if code == 'view_own' or role not in _SCOPES_BY_ROLE:
        return []
    if code == 'view_other_teams':
        return ['all_teams', 'organization']
    scopes = list(_SCOPES_BY_ROLE[role])
    if code in _RELATION_CODES:
        scopes.remove('own')
    return scopes


# Permissions that are major changes and need a written justification when enabled.
def is_major(code, scope_code, enabled):
    return bool(enabled) and (code in ('delete', 'view_other_teams')
                              or scope_code in ('all_teams', 'organization'))
