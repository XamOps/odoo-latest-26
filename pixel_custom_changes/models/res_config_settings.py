# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError



class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    easylead_url = fields.Char(config_parameter='pixel_custom_changes.easylead_url', readonly=False)
    easylead_api_key = fields.Char(config_parameter='pixel_custom_changes.easylead_api_key', readonly=False)

    apollo_url = fields.Char(config_parameter='pixel_custom_changes.apollo_url', readonly=False)
    apollo_api_key = fields.Char(config_parameter='pixel_custom_changes.apollo_api_key', readonly=False)
    rocketreach_enabled = fields.Boolean(
        string="RocketReach", config_parameter='pixel_custom_changes.rocketreach_enabled')
    rocketreach_status = fields.Char(compute='_compute_rocketreach_status')

    @api.depends('rocketreach_enabled')
    def _compute_rocketreach_status(self):
        has_key = bool(self.env['rocketreach.service']._get_api_key())
        for settings in self:
            if not settings.rocketreach_enabled:
                settings.rocketreach_status = _("Disabled")
            elif has_key:
                settings.rocketreach_status = _("Configured. Use Test Connection to verify the key.")
            else:
                settings.rocketreach_status = _("Not configured: set rocketreach_api_key in odoo.conf")

    def action_rocketreach_test_connection(self):
        """Test the saved configuration. Only administrators can open Settings."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise UserError(_("Only administrators can test the RocketReach connection."))
        service = self.env['rocketreach.service']
        try:
            service.test_connection()
        except UserError as e:
            return self._rocketreach_notify(_("RocketReach connection failed"), e.args[0], 'danger')
        return self._rocketreach_notify(
            _("RocketReach"), _("Connection successful. The API key is valid."), 'success')

    def _rocketreach_notify(self, title, message, notif_type):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': title, 'message': message, 'type': notif_type, 'sticky': False},
        }
