# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools import html_escape

from markupsafe import Markup

from ..models import catalog
from ..models.access_grant import Resolver


class XammerCrmEffectiveWizard(models.TransientModel):
    _name = 'xammer.crm.effective.wizard'
    _description = 'Effective CRM Access of a User'

    user_id = fields.Many2one('res.users', string='User', domain=[('share', '=', False)], required=True)
    summary = fields.Html(compute='_compute_summary', sanitize=False)

    @staticmethod
    def _cell(text, color=None):
        style = ' style="background:%s"' % color if color else ''
        return '<td%s>%s</td>' % (style, html_escape(text or ''))

    @api.depends('user_id')
    def _compute_summary(self):
        for wiz in self:
            user = wiz.user_id.sudo()
            if not user:
                wiz.summary = False
                continue
            hierarchy_role = dict(catalog.ROLES).get(user._xammer_config_role())
            visible = editable = own = '?'
            try:
                Lead = self.env['crm.lead'].with_user(user.id).with_context(active_test=False)
                visible = Lead.search_count([])
                own = Lead.search_count([('user_id', '=', user.id)])
            except Exception:  # the user may have no CRM access at all
                pass
            parts = ['<p><b>%s</b> (%s). Leads currently visible: <b>%s</b>, of which owned: <b>%s</b>.</p>' % (
                html_escape(user.name), html_escape(user._xammer_hierarchy_role()), visible, own)]
            role = user._xammer_config_role()
            if not role:
                parts.append('<p>This user is not governed by the permission matrix (Head of Sales, CRM '
                             'Administrator, Super Administrator or no sales role). Access follows the '
                             'standard "All Documents" or administrator rules.</p>')
                wiz.summary = Markup(''.join(parts))
                continue
            resolver = Resolver(self.env)
            teams = self.env['crm.team'].sudo().search([
                '|', '|', ('user_id', '=', user.id), ('sales_manager_id', '=', user.id),
                ('crm_team_member_ids', 'any', [('user_id', '=', user.id), ('active', '=', True)])])
            parts.append('<p>Role: <b>%s</b>. Teams: %s</p>' % (
                html_escape(hierarchy_role), html_escape(', '.join(teams.mapped('name')) or 'none'))
            )
            parts.append('<table class="table table-sm"><thead><tr><th>Permission</th><th>Team</th>'
                         '<th>Allowed</th><th>Scope</th><th>Source</th><th>Note</th></tr></thead><tbody>')
            for code, label, _op in catalog.PERMISSIONS:
                base = resolver.resolve(role, code, user.id, None)
                rows = [(None, base)]
                for team in teams:
                    eff = resolver.resolve(role, code, user.id, team.id)
                    if (eff['enabled'], eff['scope'], eff['source']) != (base['enabled'], base['scope'], base['source']):
                        rows.append((team, eff))
                for team, eff in rows:
                    color = '#d9f2d9' if eff['enabled'] else '#f8d7da'
                    parts.append('<tr>%s%s%s%s%s%s</tr>' % (
                        self._cell(label if team is None else ''),
                        self._cell(team.name if team else 'all'),
                        self._cell('Yes' if eff['enabled'] else 'No', color),
                        self._cell(catalog.SCOPE_NAME.get(eff['scope'], '') if eff['enabled'] else ''),
                        self._cell(eff['source']),
                        self._cell(eff['note'])))
            parts.append('</tbody></table>')
            wiz.summary = Markup(''.join(parts))
