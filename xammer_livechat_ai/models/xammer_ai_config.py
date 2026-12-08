# -*- coding: utf-8 -*-
"""Runtime configuration. The Gemini API key comes only from the server configuration file (odoo.conf):

    [options]
    xammer_gemini_api_key = <key>

It is never written to the database, sent to the browser, or logged. Everything else is a normal,
non-secret system parameter edited in Settings.
"""
from odoo import api, models
from odoo.tools import config

API_KEY_OPTION = 'xammer_gemini_api_key'
DEFAULT_MODEL = 'gemini-3.8-flash'  # listed as Stable in Google's model catalogue at implementation time
DEFAULT_TIMEOUT = 20
DEFAULT_MAX_CONVERSATIONS_PER_DAY = 3

PARAM_PREFIX = 'xammer_livechat_ai.'


def get_api_key():
    value = config.get(API_KEY_OPTION)
    return value.strip() if isinstance(value, str) else ''


class XammerAiConfig(models.AbstractModel):
    _name = 'xammer.ai.config'
    _description = 'Xammer AI runtime configuration'

    @api.model
    def _get_param(self, key, default):
        return self.env['ir.config_parameter'].sudo().get_param(PARAM_PREFIX + key, default)

    @api.model
    def _get_float(self, key, default):
        try:
            return float(self._get_param(key, default))
        except (TypeError, ValueError):
            return float(default)

    @api.model
    def _get_int(self, key, default, minimum=0, maximum=None):
        try:
            value = int(float(self._get_param(key, default)))
        except (TypeError, ValueError):
            value = int(default)
        value = max(minimum, value)
        return min(maximum, value) if maximum is not None else value

    @api.model
    def _settings(self):
        return {
            'provider': 'gemini',
            'model': (self._get_param('model', DEFAULT_MODEL) or DEFAULT_MODEL).strip(),
            'timeout': self._get_int('timeout', DEFAULT_TIMEOUT, minimum=5, maximum=60),
            'price_input_per_1m': self._get_float('price_input_per_1m', 0.0),
            'price_output_per_1m': self._get_float('price_output_per_1m', 0.0),
            'max_conversations_per_day': self._get_int('max_conversations_per_day', DEFAULT_MAX_CONVERSATIONS_PER_DAY, minimum=0),
        }

    @api.model
    def _make_ai_service(self):
        """Build the AI service. Returns a service whose provider is None when no key is configured."""
        from ..services.ai_service import AiService
        from ..services.providers import ProviderError, get_provider
        settings = self._settings()
        try:
            provider = get_provider(settings['provider'], api_key=get_api_key(), model=settings['model'])
        except ProviderError:
            provider = None
        return AiService(provider, timeout=settings['timeout']), settings
