# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import config
from odoo.tests.common import TransactionCase

REQUEST = 'odoo.addons.pixel_custom_changes.models.rocketreach_service.requests.request'
SLEEP = 'odoo.addons.pixel_custom_changes.models.rocketreach_service.time.sleep'
API_KEY = 'secret-key-123'

PROFILE = {
    'id': 42, 'status': 'complete', 'name': 'Jamie Gullbrand',
    'current_title': 'VP Sales', 'current_employer': 'Acme Inc',
    'current_employer_website': 'https://acme.test', 'linkedin_url': 'https://www.linkedin.com/in/jamie',
    'location': 'Austin, Texas, United States', 'city': 'Austin', 'region': 'TX', 'country_code': 'US',
    'current_employer_industry': 'Software', 'skills': ['Sales', 'SaaS'],
    'recommended_professional_email': 'jamie@acme.test',
    'emails': [{'email': 'jamie@gmail.test', 'type': 'personal'}],
    'phones': [{'number': '+1 555-0100', 'recommended': True}],
}


def response(status=200, payload=None, headers=None):
    resp = MagicMock()
    resp.status_code = status
    resp.headers = headers or {}
    resp.json.return_value = payload if payload is not None else {}
    return resp


@tagged('post_install', '-at_install')
class TestRocketReach(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        key_patch = patch.dict(config.options, {'rocketreach_api_key': API_KEY})
        key_patch.start()
        cls.addClassCleanup(key_patch.stop)

        icp = cls.env['ir.config_parameter'].sudo()
        icp.set_param('pixel_custom_changes.rocketreach_enabled', 'True')

        cls.crm_user = cls.env['res.users'].create({
            'name': 'CRM User', 'login': 'crm_user_rr',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id,
                                  cls.env.ref('sales_team.group_sale_salesman').id])],
        })
        cls.plain_user = cls.env['res.users'].create({
            'name': 'Plain User', 'login': 'plain_user_rr',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.lead = cls.env['crm.lead'].with_user(cls.crm_user).create({
            'name': 'Test lead', 'contact_name': 'Jamie Gullbrand', 'partner_name': 'Acme Inc',
        })
        cls.service = cls.env['rocketreach.service']

    # -- helpers ---------------------------------------------------------
    def _fetch(self, lead=None, side_effect=None, return_value=None):
        lead = lead or self.lead
        with patch(REQUEST, side_effect=side_effect, return_value=return_value) as mocked, patch(SLEEP):
            result = lead.action_rocketreach_fetch()
        return result, mocked

    def _wizard_from(self, result):
        self.assertEqual(result.get('res_model'), 'crm.lead.rocketreach.wizard', result)
        return self.env['crm.lead.rocketreach.wizard'].with_user(self.crm_user).browse(result['res_id'])

    def _review(self, profile=None):
        profile = dict(PROFILE, **(profile or {}))
        result, _mocked = self._fetch(side_effect=[
            response(200, {'profiles': [{'id': 42}]}), response(200, profile)])
        return self._wizard_from(result)

    def _notification(self, result):
        self.assertEqual(result.get('tag'), 'display_notification', result)
        return result['params']

    @property
    def _lead(self):
        return self.lead.with_user(self.crm_user)

    def setUp(self):
        super().setUp()
        self.lead = self.lead.with_user(self.crm_user)

    # -- configuration / authentication ----------------------------------
    def test_not_configured_disabled(self):
        self.env['ir.config_parameter'].sudo().set_param('pixel_custom_changes.rocketreach_enabled', 'False')
        result, mocked = self._fetch()
        params = self._notification(result)
        self.assertEqual(params['type'], 'danger')
        self.assertIn('disabled', params['message'])
        mocked.assert_not_called()

    def test_not_configured_missing_key(self):
        with patch.dict(config.options, {'rocketreach_api_key': ''}):
            result, mocked = self._fetch()
        self.assertIn('not configured', self._notification(result)['message'])
        mocked.assert_not_called()

    def test_api_key_sent_in_header_only(self):
        self._review()
        with patch(REQUEST, return_value=response(200, {'id': 1})) as mocked:
            self.service.test_connection()
        kwargs = mocked.call_args.kwargs
        self.assertEqual(kwargs['headers']['Api-Key'], API_KEY)
        self.assertNotIn(API_KEY, str(kwargs['params']))

    def test_authentication_failure_hides_details(self):
        result, _m = self._fetch(return_value=response(401, {'message': 'Invalid API Key', 'detail': 'internal'}))
        params = self._notification(result)
        self.assertEqual(params['type'], 'danger')
        self.assertIn('rejected the API key', params['message'])
        self.assertNotIn(API_KEY, params['message'])
        self.assertNotIn('internal', params['message'])

    def test_connection_test(self):
        with patch(REQUEST, return_value=response(200, {})):
            self.assertTrue(self.service.test_connection())
        with patch(REQUEST, return_value=response(401)):
            with self.assertRaises(UserError):
                self.service.test_connection()

    def test_settings_test_connection_button(self):
        admin_settings = self.env['res.config.settings'].create({})
        with patch(REQUEST, return_value=response(200, {})):
            params = self._notification(admin_settings.action_rocketreach_test_connection())
        self.assertEqual(params['type'], 'success')
        with patch(REQUEST, return_value=response(401)):
            params = self._notification(admin_settings.action_rocketreach_test_connection())
        self.assertEqual(params['type'], 'danger')

    def test_settings_test_connection_requires_admin(self):
        settings = self.env['res.config.settings'].with_user(self.crm_user)
        with self.assertRaises(AccessError):
            settings.create({})

    # -- lookup ----------------------------------------------------------
    def test_successful_lookup_single_match(self):
        wizard = self._review()
        self.assertEqual(wizard.state, 'review')
        lines = {l.field_name: l for l in wizard.line_ids}
        self.assertEqual(lines['function'].new_value, 'VP Sales')
        self.assertEqual(lines['email_from'].new_value, 'jamie@acme.test')
        self.assertEqual(lines['phone'].new_value, '+1 555-0100')
        self.assertEqual(lines['country_id'].new_value, 'United States')
        self.assertEqual(lines['state_id'].status, 'new')
        self.assertEqual(lines['partner_name'].status, 'same')
        self.assertNotIn('jamie@gmail.test', ''.join(wizard.line_ids.mapped('new_value')),
                         "personal emails must not be offered")

    def test_lookup_by_linkedin_url_skips_search(self):
        self.lead.linkedin_url = 'https://www.linkedin.com/in/jamie'
        result, mocked = self._fetch(return_value=response(200, PROFILE))
        self._wizard_from(result)
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(mocked.call_args.kwargs['params'], {'linkedin_url': 'https://www.linkedin.com/in/jamie'})

    def test_no_matching_profile(self):
        result, _m = self._fetch(return_value=response(200, {'profiles': []}))
        params = self._notification(result)
        self.assertEqual(params['type'], 'warning')
        self.assertIn('No matching person', params['message'])

    def test_lookup_404_is_no_match(self):
        self.lead.email_from = 'jamie@acme.test'
        result, _m = self._fetch(return_value=response(404))
        self.assertIn('No matching person', self._notification(result)['message'])

    def test_multiple_matches_require_selection(self):
        profiles = [
            {'id': 1, 'name': 'Jamie Gullbrand', 'current_employer': 'Acme Inc'},
            {'id': 2, 'name': 'Jamie Gullbrand', 'current_employer': 'Acme Ltd'},
        ]
        result, mocked = self._fetch(return_value=response(200, {'profiles': profiles}))
        wizard = self._wizard_from(result)
        self.assertEqual(wizard.state, 'select')
        self.assertEqual(len(wizard.candidate_ids), 2)
        self.assertFalse(wizard.line_ids)
        self.assertEqual(mocked.call_count, 1, "no lookup (credit) before the user picks someone")

        with patch(REQUEST, return_value=response(200, dict(PROFILE, id=2))) as mocked, patch(SLEEP):
            result = wizard.candidate_ids.filtered(lambda c: c.rr_id == 2).action_select()
        self.assertEqual(mocked.call_args.kwargs['params'], {'id': 2})
        self.assertEqual(self._wizard_from(result).state, 'review')

    def test_insufficient_information(self):
        lead = self.env['crm.lead'].with_user(self.crm_user).create({'name': 'Empty', 'contact_name': 'Only Name'})
        result, mocked = self._fetch(lead=lead)
        self.assertIn('Not enough information', self._notification(result)['message'])
        mocked.assert_not_called()

    def test_company_only_lists_people_and_never_auto_selects(self):
        lead = self.env['crm.lead'].with_user(self.crm_user).create({'name': 'Co', 'partner_name': 'Acme Inc'})
        result, mocked = self._fetch(lead=lead, return_value=response(
            200, {'profiles': [{'id': 7, 'name': 'Solo Person', 'current_employer': 'Acme Inc'}]}))
        wizard = self._wizard_from(result)
        self.assertEqual(wizard.state, 'select')
        self.assertEqual(len(wizard.candidate_ids), 1)
        self.assertEqual(mocked.call_count, 1, "no lookup before the user chooses")
        self.assertEqual(mocked.call_args.kwargs['json']['query'], {'current_employer': ['Acme Inc']})

    def test_company_and_job_position_filter(self):
        lead = self.env['crm.lead'].with_user(self.crm_user).create(
            {'name': 'Co', 'partner_name': 'Acme Inc', 'function': 'CEO', 'city': 'Austin'})
        result, mocked = self._fetch(lead=lead, return_value=response(200, {'profiles': [
            {'id': 1, 'name': 'A'}, {'id': 2, 'name': 'B'}]}))
        self.assertEqual(self._wizard_from(result).state, 'select')
        self.assertEqual(mocked.call_args.kwargs['json']['query'],
                         {'current_employer': ['Acme Inc'], 'current_title': ['CEO']})

    def test_company_only_no_match(self):
        lead = self.env['crm.lead'].with_user(self.crm_user).create({'name': 'Co', 'partner_name': 'Nowhere'})
        result, _m = self._fetch(lead=lead, return_value=response(200, {'profiles': []}))
        self.assertIn('No matching person', self._notification(result)['message'])

    # -- failures --------------------------------------------------------
    def test_timeout(self):
        result, _m = self._fetch(side_effect=requests.exceptions.Timeout('boom'))
        self.assertIn('did not answer in time', self._notification(result)['message'])

    def test_network_failure(self):
        result, _m = self._fetch(side_effect=requests.exceptions.ConnectionError('dns secret'))
        message = self._notification(result)['message']
        self.assertIn('could not be reached', message)
        self.assertNotIn('dns secret', message)

    def test_rate_limit(self):
        result, _m = self._fetch(return_value=response(429, headers={'Retry-After': '7'}))
        self.assertIn('rate limit', self._notification(result)['message'])
        self.assertIn('7 seconds', self._notification(result)['message'])

    def test_credits_exhausted(self):
        result, _m = self._fetch(return_value=response(403))
        self.assertIn('no credits', self._notification(result)['message'])

    def test_service_unavailable(self):
        for status in (500, 503):
            result, _m = self._fetch(return_value=response(status))
            self.assertIn('unavailable', self._notification(result)['message'])

    def test_invalid_json(self):
        bad = response(200)
        bad.json.side_effect = ValueError('no json')
        result, _m = self._fetch(return_value=bad)
        self.assertIn('unexpected answer', self._notification(result)['message'])

    def test_polling_until_complete(self):
        in_progress = dict(PROFILE, status='progress', recommended_professional_email=None)
        result, mocked = self._fetch(side_effect=[
            response(200, {'profiles': [{'id': 42}]}),
            response(200, in_progress),
            response(200, [dict(PROFILE)]),
        ])
        self.assertEqual(self._wizard_from(result).note, '')
        self.assertEqual(mocked.call_args.args[1].rsplit('/', 1)[-1], 'checkStatus')

    def test_incomplete_lookup_warns(self):
        in_progress = dict(PROFILE, status='progress')
        result, _m = self._fetch(side_effect=[response(200, {'profiles': [{'id': 42}]})]
                                 + [response(200, in_progress)] * 5)
        self.assertIn('not finished', self._wizard_from(result).note)

    def test_missing_and_null_fields(self):
        sparse = {'id': 42, 'status': 'complete', 'name': 'Jamie Gullbrand', 'emails': None, 'phones': None,
                  'current_title': None, 'skills': None, 'city': None, 'country_code': None,
                  'current_employer_domain': 'acme.test'}
        wizard = self._review(profile={k: None for k in PROFILE} | sparse)
        lines = {l.field_name: l for l in wizard.line_ids}
        self.assertEqual(lines['website'].new_value, 'https://acme.test')
        for missing in ('function', 'email_from', 'phone', 'city', 'country_id', 'state_id', 'description'):
            self.assertNotIn(missing, lines)

    def test_profile_without_usable_data(self):
        result, _m = self._fetch(side_effect=[
            response(200, {'profiles': [{'id': 42}]}), response(200, {'id': 42, 'status': 'complete'})])
        self.assertIn('no usable information', self._notification(result)['message'])

    # -- updating the lead -----------------------------------------------
    def test_update_fills_empty_fields_only_by_default(self):
        self.lead.function = 'CTO'
        wizard = self._review()
        by_name = {l.field_name: l for l in wizard.line_ids}
        self.assertTrue(by_name['email_from'].apply)
        self.assertEqual(by_name['function'].status, 'different')
        self.assertFalse(by_name['function'].apply, "existing values are never pre-selected")

        count = self.env['crm.lead'].search_count([])
        result = wizard.action_update_lead()
        self.assertEqual(self._notification(result)['type'], 'success')
        self.assertEqual(self.lead.email_from, 'jamie@acme.test')
        self.assertEqual(self.lead.phone, '+1 555-0100')
        self.assertEqual(self.lead.country_id.code, 'US')
        self.assertEqual(self.lead.state_id.code, 'TX')
        self.assertEqual(self.lead.function, 'CTO', "existing value must not be overwritten")
        self.assertEqual(self.env['crm.lead'].search_count([]), count, "no duplicate lead")

    def test_update_overwrites_only_when_user_selects(self):
        self.lead.function = 'CTO'
        wizard = self._review()
        wizard.line_ids.filtered(lambda l: l.field_name == 'function').apply = True
        wizard.action_update_lead()
        self.assertEqual(self.lead.function, 'VP Sales')

    def test_notes_are_appended(self):
        self.lead.description = '<p>Existing note</p>'
        wizard = self._review()
        wizard.line_ids.filtered(lambda l: l.field_name == 'description').apply = True
        wizard.action_update_lead()
        self.assertIn('Existing note', self.lead.description)
        self.assertIn('VP Sales', self.lead.description)

    def test_field_filled_after_review_is_not_overwritten(self):
        wizard = self._review()
        self.lead.phone = '+33 1 23 45 67 89'
        result = wizard.action_update_lead()
        self.assertEqual(self.lead.phone, '+33 1 23 45 67 89')
        self.assertIn('Skipped', self._notification(result)['message'])

    def test_nothing_selected_changes_nothing(self):
        wizard = self._review()
        wizard.line_ids.apply = False
        before = self.lead.read(['email_from', 'phone', 'city'])
        result = wizard.action_update_lead()
        self.assertEqual(self._notification(result)['type'], 'warning')
        self.assertEqual(self.lead.read(['email_from', 'phone', 'city']), before)

    def test_update_keeps_relations(self):
        partner = self.env['res.partner'].create({'name': 'Linked Partner'})
        self.lead.partner_id = partner
        team = self.lead.team_id
        wizard = self._review()
        wizard.action_update_lead()
        self.assertEqual(self.lead.partner_id, partner)
        self.assertEqual(self.lead.team_id, team)

    # -- permissions -----------------------------------------------------
    def test_fetch_requires_crm_group(self):
        lead = self.lead.sudo().with_user(self.plain_user)
        with self.assertRaises(AccessError):
            lead.action_rocketreach_fetch()

    def test_update_requires_crm_group(self):
        wizard = self._review()
        with self.assertRaises(AccessError):
            wizard.sudo().with_user(self.plain_user).action_update_lead()

    def test_api_key_never_stored_in_database(self):
        self.assertFalse(self.env['ir.config_parameter'].sudo().search(
            [('key', 'ilike', 'rocketreach_api_key')]))
