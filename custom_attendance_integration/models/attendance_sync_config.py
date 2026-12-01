# -*- coding: utf-8 -*-
import hmac
import logging
import os
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.base.models.res_partner import _tz_get

from ..services import sql_server_client as sql_client

ADMIN_GROUP = 'hr_attendance.group_hr_attendance_manager'
_logger = logging.getLogger(__name__)
# value of the ATTENDANCE_SOURCE environment variable -> provider_type
SOURCE_ENV_TYPES = {'dummy': 'dummy_api', 'sqlserver': 'sqlserver'}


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
        selection=[('dummy_api', "Dummy API"), ('sqlserver', "SQL Server")], required=True, default='dummy_api',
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
    enforce_attendance_date = fields.Boolean(
        string="Reject Mismatching Dates", default=True,
        help="Reject rows whose check-in is not on the source's attendance date (e.g. a late-night "
             "punch of the previous day filed under the next day). Rejected rows are listed in the sync log.")

    # SQL Server provider. The password is never stored in Odoo: it is read from SQL_SERVER_PASSWORD.
    # Each SQL_SERVER_* environment variable, when set, overrides the matching field below.
    sql_host = fields.Char(string="Host", help="Private IP or DNS name of the SQL Server. Env: SQL_SERVER_HOST.")
    sql_port = fields.Integer(string="Port", default=1433, help="Env: SQL_SERVER_PORT.")
    sql_database = fields.Char(string="Database", help="Env: SQL_SERVER_DATABASE.")
    sql_username = fields.Char(string="Username", help="Use a read-only login. Env: SQL_SERVER_USERNAME.")
    sql_driver = fields.Char(
        string="ODBC Driver", default='ODBC Driver 18 for SQL Server', help="Env: SQL_SERVER_DRIVER.")
    sql_encrypt = fields.Boolean(string="Encrypt", default=True, help="Env: SQL_SERVER_ENCRYPT.")
    sql_trust_certificate = fields.Boolean(
        string="Trust Server Certificate", default=False,
        help="Only enable for a self-signed certificate on a private network. Env: SQL_SERVER_TRUST_CERTIFICATE.")
    sql_table = fields.Char(string="Table", default='attendanceLogs')
    sql_connect_timeout = fields.Integer(string="Connect Timeout (s)", default=10)
    sql_query_timeout = fields.Integer(string="Query Timeout (s)", default=30)
    sql_batch_size = fields.Integer(
        string="Batch Size", default=5000, help="Maximum source rows read per synchronization.")
    diagnostic_report = fields.Text(
        string="Last Diagnostic", readonly=True, copy=False,
        help="Result of the last Run Diagnostics (no credentials are included).")
    diagnostic_date = fields.Datetime(string="Diagnostic Date", readonly=True, copy=False)
    last_source_id = fields.Integer(
        string="Last Source Log ID", readonly=True, copy=False,
        help="Highest attendanceLogs.AttendanceLogId processed. The next run reads only newer rows.")
    last_sync_date = fields.Datetime(readonly=True, copy=False)
    last_sync_state = fields.Selection(
        [('running', "Running"), ('success', "Success"), ('partial', "Partial"), ('failed', "Failed")],
        readonly=True, copy=False)
    log_ids = fields.One2many('attendance.sync.log', 'config_id', string="Logs")
    log_count = fields.Integer(compute='_compute_log_count')

    _code_uniq = models.Constraint('unique (code)', "The provider code must be unique.")

    @api.constrains('sql_table')
    def _check_sql_table(self):
        for config in self.filtered(lambda c: c.provider_type == 'sqlserver'):
            if not config.sql_table or not sql_client.TABLE_RE.match(config.sql_table):
                raise ValidationError(_("The table must be a plain name such as attendanceLogs or dbo.attendanceLogs."))

    @api.constrains('sql_port', 'sql_connect_timeout', 'sql_query_timeout', 'sql_batch_size')
    def _check_sql_numbers(self):
        for config in self.filtered(lambda c: c.provider_type == 'sqlserver'):
            if not 0 < config.sql_port < 65536 or min(
                    config.sql_connect_timeout, config.sql_query_timeout, config.sql_batch_size) < 1:
                raise ValidationError(_("The port, timeouts and batch size must be positive numbers."))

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

    def action_test_connection(self):
        """Run the read-only SQL Server diagnostic and keep its report on the provider."""
        self._check_admin()
        self.ensure_one()
        config = self.sudo()
        steps = config._get_provider()._diagnose(config)
        status, message = sql_client.summary(steps)
        config.write({'diagnostic_report': sql_client.format_report(steps), 'diagnostic_date': fields.Datetime.now()})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': {sql_client.OK: _("Connection OK"), sql_client.WARN: _("Connection OK with a warning")}.get(
                    status, _("Connection failed")),
                'message': message,
                'type': {sql_client.OK: 'success', sql_client.WARN: 'warning'}.get(status, 'danger'),
                'sticky': status != sql_client.OK,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_reset_watermark(self):
        """Re-read from the lookback window on the next run (duplicates are prevented by external_ref)."""
        self._check_admin()
        self.last_source_id = 0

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
        domain = []
        source = os.environ.get('ATTENDANCE_SOURCE', '').strip().lower()
        if source:
            if source not in SOURCE_ENV_TYPES:
                _logger.error("ATTENDANCE_SOURCE=%r is invalid (use 'dummy' or 'sqlserver'); nothing synchronized.", source)
                return
            domain = [('provider_type', '=', SOURCE_ENV_TYPES[source])]
        for config in self.search(domain):
            self.env['attendance.sync.service']._run_sync(config, trigger='cron')
