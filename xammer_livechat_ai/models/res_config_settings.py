# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import AccessError

from .xammer_ai_config import API_KEY_OPTION, DEFAULT_MAX_CONVERSATIONS_PER_DAY, DEFAULT_MODEL, DEFAULT_TIMEOUT, get_api_key


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Non-secret settings only. The API key is read from the server configuration file (never stored here).
    xammer_model = fields.Char('Gemini Model', config_parameter='xammer_livechat_ai.model', default=DEFAULT_MODEL)
    xammer_timeout = fields.Integer('AI Timeout (s)', config_parameter='xammer_livechat_ai.timeout', default=DEFAULT_TIMEOUT)
    xammer_price_input_per_1m = fields.Float(
        'Input Price per 1M Tokens (USD)', config_parameter='xammer_livechat_ai.price_input_per_1m', digits=(16, 4))
    xammer_price_output_per_1m = fields.Float(
        'Output Price per 1M Tokens (USD)', config_parameter='xammer_livechat_ai.price_output_per_1m', digits=(16, 4))
    xammer_max_conversations_per_day = fields.Integer(
        'Conversations per Visitor per 24 h', config_parameter='xammer_livechat_ai.max_conversations_per_day',
        default=DEFAULT_MAX_CONVERSATIONS_PER_DAY, help='0 disables the limit.')
    xammer_api_key_configured = fields.Boolean('Gemini API Key Configured', compute='_compute_xammer_api_key_configured')
    xammer_api_key_option = fields.Char(compute='_compute_xammer_api_key_configured')

    def _compute_xammer_api_key_configured(self):
        configured = bool(get_api_key())  # only a yes/no is exposed, never the value
        for settings in self:
            settings.xammer_api_key_configured = configured
            settings.xammer_api_key_option = API_KEY_OPTION

    def action_xammer_test_connection(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(self.env._('Only administrators can test the AI connection.'))
        self.ensure_one()
        self.execute()  # save the model / timeout being edited
        from ..services.prompt import RESPONSE_SCHEMA
        from ..services.providers import ProviderError, get_provider
        settings = self.env['xammer.ai.config']._settings()
        try:
            provider = get_provider(settings['provider'], api_key=get_api_key(), model=settings['model'])
            result = provider.generate(
                'Reply with JSON. reply must be "pong". All booleans false except answer_available true.',
                [{'role': 'user', 'text': 'ping'}],
                response_schema=RESPONSE_SCHEMA,
                timeout=settings['timeout'],
            )
            message = self.env._('Connected to %(model)s (%(tokens)s tokens used).',
                                 model=result.model, tokens=result.usage.total_tokens)
            kind = 'success'
        except ProviderError as err:
            message = self.env._('Connection failed: %s', err.message)
            kind = 'danger'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': self.env._('Gemini'), 'message': message, 'type': kind, 'sticky': kind == 'danger'},
        }
