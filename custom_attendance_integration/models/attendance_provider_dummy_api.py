# -*- coding: utf-8 -*-
import logging

import requests

from odoo import _, fields, models
from odoo.exceptions import UserError

from .tools import DUMMY_ENDPOINT

_logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 30


class AttendanceProviderDummyApi(models.AbstractModel):
    _name = 'attendance.provider.dummy_api'
    _inherit = 'attendance.provider.base'
    _description = "Dummy HTTP API Attendance Provider"

    def _fetch_records(self, config, date_from, date_to):
        url = config.api_url or (
            self.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/') + DUMMY_ENDPOINT)
        params = {
            'date_from': fields.Date.to_string(date_from),
            'date_to': fields.Date.to_string(date_to),
            'include_invalid': '1' if config.dummy_include_invalid else '0',
        }
        headers = {'Authorization': 'Bearer %s' % (config.api_token or '')}
        try:
            response = requests.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            _logger.warning("Attendance provider %s request failed: %s", config.code, exc)
            raise UserError(_("Could not retrieve attendance from the API: %s", exc)) from exc
        if not isinstance(payload, dict) or not payload.get('success') or not isinstance(payload.get('data'), list):
            raise UserError(_("The attendance API returned an unexpected response."))
        return payload['data']
