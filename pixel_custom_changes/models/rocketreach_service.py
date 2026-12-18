# -*- coding: utf-8 -*-
"""RocketReach API client.

All calls go through the Odoo backend. The API key comes only from the server
configuration file (odoo.conf), like the other project secrets:

    [options]
    rocketreach_api_key = <key>

It is never written to the database, sent to the browser, or logged.

The service returns *normalized* contact dictionaries so that another data
provider can be added later by exposing the same methods
(``is_configured``, ``search_people``, ``lookup_person``, ``test_connection``).
"""
import logging
import time

import requests

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools import config

_logger = logging.getLogger(__name__)

PARAM_ENABLED = 'pixel_custom_changes.rocketreach_enabled'
API_KEY_OPTION = 'rocketreach_api_key'


class RocketReachNotFound(UserError):
    """No person matches the submitted information."""


class RocketReachService(models.AbstractModel):
    _name = 'rocketreach.service'
    _description = 'RocketReach API Service'

    BASE_URL = 'https://api.rocketreach.co/api/v2'
    TIMEOUT = (5, 20)  # (connect, read) seconds
    POLL_ATTEMPTS = 4
    POLL_INTERVAL = 2  # seconds
    SEARCH_PAGE_SIZE = 10

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    @api.model
    def _get_api_key(self):
        key = config.get(API_KEY_OPTION)
        return key.strip() if isinstance(key, str) else ''

    @api.model
    def is_enabled(self):
        return self.env['ir.config_parameter'].sudo().get_param(PARAM_ENABLED) == 'True'

    @api.model
    def is_configured(self):
        return self.is_enabled() and bool(self._get_api_key())

    @api.model
    def _check_configured(self):
        if not self.is_enabled():
            raise UserError(_("The RocketReach integration is disabled. Please contact your administrator."))
        if not self._get_api_key():
            raise UserError(_("The RocketReach integration is not configured. Please contact your administrator."))

    # ------------------------------------------------------------------
    # HTTP layer
    # ------------------------------------------------------------------
    @api.model
    def _request(self, method, path, params=None, json=None):
        """Send a request and return the decoded JSON body.

        Every failure is converted to a UserError with a message that is safe
        to show to a CRM user. Request parameters and bodies are never logged.
        """
        self._check_configured()
        try:
            response = requests.request(
                method,
                f'{self.BASE_URL}{path}',
                headers={'Api-Key': self._get_api_key(), 'Accept': 'application/json'},
                params=params,
                json=json,
                timeout=self.TIMEOUT,
            )
        except requests.exceptions.Timeout:
            _logger.warning("RocketReach %s %s: timeout", method, path)
            raise UserError(_("RocketReach did not answer in time. Please try again in a moment."))
        except requests.exceptions.RequestException:
            _logger.warning("RocketReach %s %s: network failure", method, path)
            raise UserError(_("RocketReach could not be reached. Please check the connection and try again."))

        status = response.status_code
        if status >= 400:
            _logger.warning("RocketReach %s %s: HTTP %s", method, path, status)
            self._raise_for_status(response)
        try:
            return response.json()
        except ValueError:
            _logger.warning("RocketReach %s %s: invalid JSON body", method, path)
            raise UserError(_("RocketReach returned an unexpected answer. Please try again later."))

    @api.model
    def _raise_for_status(self, response):
        status = response.status_code
        if status == 401:
            raise UserError(_("RocketReach rejected the API key. Please contact your administrator."))
        if status in (402, 403):
            raise UserError(_(
                "The RocketReach account cannot perform this lookup (no credits left or insufficient "
                "permissions). Please contact your administrator."))
        if status == 404:
            raise RocketReachNotFound(_("No matching person was found on RocketReach."))
        if status == 429:
            retry_after = response.headers.get('Retry-After', '')
            if str(retry_after).isdigit():
                raise UserError(_("RocketReach rate limit reached. Please retry in %s seconds.", retry_after))
            raise UserError(_("RocketReach rate limit reached. Please retry in a moment."))
        if status == 400:
            raise UserError(_("RocketReach could not use the information on this lead. Please check it and try again."))
        raise UserError(_("RocketReach is currently unavailable. Please try again later."))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @api.model
    def test_connection(self):
        """Validate the API key against the account endpoint (consumes no credit)."""
        self._request('GET', '/account/')
        return True

    @api.model
    def search_people(self, name=None, employer=None, title=None, location=None):
        """Search profiles (no contact data, no credit used).

        :return: list of candidate dicts: rr_id, name, title, employer, location, linkedin_url
        """
        query = {}
        if name:
            query['name'] = [name]
        if employer:
            query['current_employer'] = [employer]
        if title:
            query['current_title'] = [title]
        if location:
            query['location'] = [location]
        if not query:
            raise UserError(_("Not enough information to search RocketReach."))
        data = self._request('POST', '/person/search', json={
            'query': query, 'start': 1, 'page_size': self.SEARCH_PAGE_SIZE,
        })
        profiles = (data or {}).get('profiles') if isinstance(data, dict) else None
        candidates = []
        for profile in profiles or []:
            if not isinstance(profile, dict) or not profile.get('id'):
                continue
            candidates.append({
                'rr_id': profile['id'],
                'name': profile.get('name') or '',
                'title': profile.get('current_title') or '',
                'employer': profile.get('current_employer') or '',
                'location': profile.get('location') or '',
                'linkedin_url': profile.get('linkedin_url') or '',
            })
        return candidates

    @api.model
    def lookup_person(self, rr_id=None, linkedin_url=None, email=None, name=None, employer=None):
        """Look up one person (consumes a lookup credit).

        :return: normalized contact dict, with ``complete`` telling whether
                 RocketReach finished its lookup.
        """
        params = {}
        if rr_id:
            params['id'] = rr_id
        elif linkedin_url:
            params['linkedin_url'] = linkedin_url
        elif email:
            params['email'] = email
        elif name and employer:
            params['name'] = name
            params['current_employer'] = employer
        else:
            raise UserError(_("Not enough information to look up a person on RocketReach."))
        profile = self._request('GET', '/person/lookup', params=params)
        profile = self._single_profile(profile)
        if not profile:
            raise RocketReachNotFound(_("No matching person was found on RocketReach."))

        attempts = 0
        while profile.get('status') != 'complete' and profile.get('id') and attempts < self.POLL_ATTEMPTS:
            attempts += 1
            time.sleep(self.POLL_INTERVAL)
            polled = self._single_profile(
                self._request('GET', '/person/checkStatus', params={'ids': profile['id']}))
            if polled:
                profile = polled
        self._log_phone_diagnostic(profile, attempts)  # TEMPORARY: remove after diagnosing phones
        return self._normalize_profile(profile)

    @api.model
    def _log_phone_diagnostic(self, profile, attempts):
        """TEMPORARY. Logs the shape of a lookup answer: field names and counts only.

        No value (name, email, phone number) and no key is written.
        """
        phones = profile.get('phones')
        teaser = profile.get('teaser') if isinstance(profile.get('teaser'), dict) else {}
        _logger.info(
            "RocketReach diagnostic: status=%s polls=%s keys=%s phones_type=%s phones_count=%s "
            "phone_types=%s emails_count=%s teaser_keys=%s teaser_phones=%s",
            profile.get('status'), attempts, sorted(profile.keys()),
            type(phones).__name__, len(phones) if isinstance(phones, list) else None,
            sorted({p.get('type') for p in phones if isinstance(p, dict)}) if isinstance(phones, list) else None,
            len(profile.get('emails') or []), sorted(teaser.keys()),
            len(teaser.get('phones') or []) if isinstance(teaser.get('phones'), list) else teaser.get('phones'))

    # ------------------------------------------------------------------
    # Response handling
    # ------------------------------------------------------------------
    @api.model
    def _single_profile(self, payload):
        if isinstance(payload, list):
            payload = payload[0] if payload else None
        return payload if isinstance(payload, dict) else None

    @api.model
    def _normalize_profile(self, profile):
        """Map a RocketReach profile to plain values. Any field can be missing/null."""
        def clean(value):
            return value.strip() if isinstance(value, str) and value.strip() else ''

        emails = [e for e in (profile.get('emails') or []) if isinstance(e, dict) and clean(e.get('email'))]
        professional = [e for e in emails if e.get('type') == 'professional']
        work_email = (
            clean(profile.get('recommended_professional_email'))
            or clean(profile.get('current_work_email'))
            or (clean(professional[0]['email']) if professional else '')
        )

        phones = [p for p in (profile.get('phones') or []) if isinstance(p, dict) and clean(p.get('number'))]
        phones.sort(key=lambda p: not p.get('recommended'))
        phone = clean(phones[0]['number']) if phones else ''

        website = clean(profile.get('current_employer_website'))
        domain = clean(profile.get('current_employer_domain'))
        if not website and domain:
            website = f'https://{domain}'

        name = clean(profile.get('name'))
        skills = [s for s in (profile.get('skills') or []) if isinstance(s, str) and s.strip()]
        return {
            'rr_id': profile.get('id'),
            'complete': profile.get('status') == 'complete',
            'name': name,
            'title': clean(profile.get('current_title')),
            'employer': clean(profile.get('current_employer')),
            'website': website,
            'email': work_email,
            'phone': phone,
            'linkedin_url': clean(profile.get('linkedin_url')),
            'location': clean(profile.get('location')),
            'city': clean(profile.get('city')),
            'region': clean(profile.get('region')),
            'country_code': clean(profile.get('country_code')),
            'industry': clean(profile.get('current_employer_industry')),
            'skills': skills[:10],
        }
