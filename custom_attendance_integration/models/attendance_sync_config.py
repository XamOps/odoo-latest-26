# -*- coding: utf-8 -*-
import hmac
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.base.models.res_partner import _tz_get

ADMIN_GROUP = 'hr_attendance.group_hr_attendance_manager'


class AttendanceSyncConfig(models.Model):
    _name = 'attendance.sync.config'
    _description = "Attendance Synchronization Provider"
    _order = 'name'

    name = fields.Char(required=True)
    code = fields.Char(
        required=True, copy=False,
        help="Short technical key, part of the external reference of synchronized attendances. Do not change it once data is synchronized.")
    active = fields.Boolean(default=True)
    provider_type = fields.Selection(
        selection=[('dummy_api', "Dummy API")], required=True, default='dummy_api',
        help="Data provider used to retrieve external attendance rows. Extend with selection_add "
             "and implement attendance.provider.<type>._fetch_records().")
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    api_url = fields.Char(
        string="API URL",
        help="Leave empty to use this Odoo instance (web.base.url) for the dummy provider.")
    api_token = fields.Char(
        string="API Token", copy=False, groups=ADMIN_GROUP,
        default=lambda self: secrets.token_urlsafe(32),
        help="Bearer token sent to / expected by the provider endpoint.")
    timezone = fields.Selection(
        _tz_get, string="Source Timezone", required=True,
        default=lambda self: self.env.user.tz or 'UTC',
        help="Timezone of the naive timestamps sent by the external system.")
    lookback_days = fields.Integer(
        string="Lookback Days", default=7,
        help="Number of past days requested on each synchronization.")
    dummy_include_invalid = fields.Boolean(
        string="Include Invalid Rows (Dummy)",
        help="Dummy provider only: add unknown employees, bad timestamps and duplicates to the feed to test error handling.")
    last_sync_date = fields.Datetime(readonly=True, copy=False)
    last_sync_state = fields.Selection(
        [('running', "Running"), ('success', "Success"), ('partial', "Partial"), ('failed', "Failed")],
        readonly=True, copy=False)
    log_ids = fields.One2many('attendance.sync.log', 'config_id', string="Logs")
    log_count = fields.Integer(compute='_compute_log_count')

    _code_uniq = models.Constraint('unique (code)', "The provider code must be unique.")

    @api.depends('log_ids')
    def _compute_log_count(self):
        counts = dict(self.env['attendance.sync.log']._read_group(
            [('config_id', 'in', self.ids)], ['config_id'], ['__count']))
        for config in self:
            config.log_count = counts.get(config, 0)

    # ------------------------------------------------------------------
    # Provider resolution
    # ------------------------------------------------------------------
    def _get_provider(self):
        self.ensure_one()
        provider_model = 'attendance.provider.%s' % self.provider_type
        if provider_model not in self.env:
            raise UserError(_("No provider implementation for %s.", self.provider_type))
        return self.env[provider_model]

    @api.model
    def _authenticate_token(self, token):
        """Return the active dummy-provider config matching ``token`` (constant time), else empty."""
        if not token:
            return self.browse()
        for config in self.sudo().search([('provider_type', '=', 'dummy_api')]):
            if config.api_token and hmac.compare_digest(config.api_token.encode(), token.encode()):
                return config
        return self.browse()

    # ------------------------------------------------------------------
    # Actions (backend-enforced: Attendance Administrators only)
    # ------------------------------------------------------------------
    def _check_admin(self):
        if not self.env.su and not self.env.user.has_group(ADMIN_GROUP):
            raise AccessError(_("Only Attendance Administrators can manage the synchronization."))

    def action_sync_now(self):
        self._check_admin()
        self.ensure_one()
        log = self.env['attendance.sync.service']._run_sync(self, trigger='manual')
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'attendance.sync.log',
            'res_id': log.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_seed_dummy_data(self):
        self._check_admin()
        self.ensure_one()
        if self.provider_type != 'dummy_api':
            raise UserError(_("Dummy data can only be generated for the Dummy API provider."))
        self.env['attendance.dummy.seed']._run(config=self)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _("Dummy data ready"),
                'message': _("Employees BIO001-BIO006 and sample manual attendances exist. Use Sync Now to import the biometric feed."),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_regenerate_token(self):
        self._check_admin()
        for config in self:
            config.api_token = secrets.token_urlsafe(32)

    def action_view_logs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _("Synchronization Logs"),
            'res_model': 'attendance.sync.log',
            'view_mode': 'list,form',
            'domain': [('config_id', '=', self.id)],
        }

    @api.model
    def _cron_run_sync(self):
        for config in self.search([]):
            self.env['attendance.sync.service']._run_sync(config, trigger='cron')
