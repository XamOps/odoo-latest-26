# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

import requests

from odoo.tests import BaseCase, tagged

from odoo.addons.xammer_livechat_ai.models import xammer_ai_config
from odoo.addons.xammer_livechat_ai.services.prompt import RESPONSE_SCHEMA
from odoo.addons.xammer_livechat_ai.services.providers import ProviderError, get_provider
from odoo.addons.xammer_livechat_ai.services.providers.gemini import GeminiProvider

KEY = 'test-key-SECRET-123'


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None, text=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self._text = text

    def json(self):
        if self._text is not None:
            raise ValueError('not json')
        return self._body


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({'url': url, 'json': json, 'headers': headers, 'timeout': timeout})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def ok_body(text='{"reply": "Hi"}', prompt=10, candidates=5, thoughts=3):
    return {
        'candidates': [{'content': {'role': 'model', 'parts': [{'text': 'thinking...', 'thought': True}, {'text': text}]},
                        'finishReason': 'STOP'}],
        'usageMetadata': {'promptTokenCount': prompt, 'candidatesTokenCount': candidates,
                          'thoughtsTokenCount': thoughts, 'totalTokenCount': prompt + candidates + thoughts},
        'modelVersion': 'gemini-3.8-flash-001',
    }


@tagged('post_install', '-at_install', 'xammer_livechat_ai')
class TestGeminiProvider(BaseCase):

    def provider(self, *responses):
        session = FakeSession(*responses)
        return GeminiProvider(KEY, 'gemini-3.8-flash', session=session), session

    def test_success_request_format_and_usage(self):
        provider, session = self.provider(FakeResponse(200, ok_body()))
        result = provider.generate('SYSTEM', [{'role': 'user', 'text': 'hello'}, {'role': 'assistant', 'text': 'yo'}],
                                   response_schema=RESPONSE_SCHEMA, timeout=10)
        call = session.calls[0]
        self.assertEqual(call['url'],
                         'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent')
        self.assertEqual(call['headers']['x-goog-api-key'], KEY)
        self.assertNotIn(KEY, call['url'], 'the key must never be in the URL')
        self.assertEqual(call['json']['systemInstruction'], {'parts': [{'text': 'SYSTEM'}]})
        self.assertEqual([c['role'] for c in call['json']['contents']], ['user', 'model'])
        self.assertEqual(call['json']['generationConfig']['responseMimeType'], 'application/json')
        self.assertEqual(call['json']['generationConfig']['responseJsonSchema'], RESPONSE_SCHEMA)
        self.assertNotIn('temperature', call['json']['generationConfig'])
        self.assertEqual(result.text, '{"reply": "Hi"}', 'thought parts are excluded')
        self.assertEqual(result.model, 'gemini-3.8-flash-001')
        self.assertEqual((result.usage.prompt_tokens, result.usage.output_tokens, result.usage.total_tokens), (10, 8, 18))
        self.assertNotIn(KEY, repr(provider))

    def test_invalid_key(self):
        body = {'error': {'code': 400, 'message': 'API key not valid', 'status': 'INVALID_ARGUMENT',
                          'details': [{'reason': 'API_KEY_INVALID'}]}}
        provider, session = self.provider(FakeResponse(400, body))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=10)
        self.assertEqual(ctx.exception.code, 'config_error')
        self.assertNotIn(KEY, ctx.exception.message)
        self.assertEqual(len(session.calls), 1, 'credential errors are not retried')
        provider, _session = self.provider(FakeResponse(403, {'error': {'status': 'PERMISSION_DENIED'}}))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=10)
        self.assertEqual(ctx.exception.code, 'config_error')

    def test_rate_limit_not_retried(self):
        provider, session = self.provider(FakeResponse(429, {'error': {'status': 'RESOURCE_EXHAUSTED'}}, {'Retry-After': '30'}))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=10)
        self.assertEqual(ctx.exception.code, 'rate_limited')
        self.assertEqual(ctx.exception.retry_after, 30)
        self.assertEqual(len(session.calls), 1)

    def test_server_error_retried_once(self):
        provider, session = self.provider(FakeResponse(503, {'error': {'status': 'UNAVAILABLE'}}), FakeResponse(200, ok_body()))
        result = provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=20)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(result.text, '{"reply": "Hi"}')
        provider, session = self.provider(FakeResponse(500, {}), FakeResponse(500, {}))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=20)
        self.assertEqual(ctx.exception.code, 'provider_error')
        self.assertEqual(len(session.calls), 2, 'at most one retry')

    def test_timeout_and_network(self):
        provider, session = self.provider(requests.exceptions.ReadTimeout('read timed out'))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=10)
        self.assertEqual(ctx.exception.code, 'timeout')
        self.assertEqual(len(session.calls), 1, 'timeouts are not retried')
        self.assertLessEqual(session.calls[0]['timeout'][1], 10)
        provider, session = self.provider(requests.exceptions.ConnectionError('boom'), requests.exceptions.ConnectionError('boom'))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=20)
        self.assertEqual(ctx.exception.code, 'network_error')
        provider, _ = self.provider(FakeResponse(504, {}))
        with self.assertRaises(ProviderError) as ctx:
            provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=20)
        self.assertEqual(ctx.exception.code, 'timeout')

    def test_unexpected_responses(self):
        cases = [
            (FakeResponse(200, text='<html>'), 'invalid_response'),
            (FakeResponse(200, ['not', 'a', 'dict']), 'invalid_response'),
            (FakeResponse(200, {'candidates': []}), 'empty'),
            (FakeResponse(200, {'promptFeedback': {'blockReason': 'SAFETY'}}), 'empty'),
            (FakeResponse(200, {'candidates': [{'content': {'parts': [{'text': '   '}]}, 'finishReason': 'MAX_TOKENS'}]}), 'empty'),
        ]
        for response, code in cases:
            provider, _ = self.provider(response)
            with self.assertRaises(ProviderError) as ctx:
                provider.generate('s', [{'role': 'user', 'text': 'x'}], timeout=10)
            self.assertEqual(ctx.exception.code, code)

    def test_configuration(self):
        with self.assertRaises(ProviderError) as ctx:
            GeminiProvider('', 'gemini-3.8-flash')
        self.assertEqual(ctx.exception.code, 'config_error')
        with self.assertRaises(ProviderError):
            GeminiProvider(KEY, 'bad/../model')
        with self.assertRaises(ProviderError):
            get_provider('unknown', api_key=KEY, model='m')
        self.assertIsInstance(get_provider('gemini', api_key=KEY, model='gemini-3.8-flash'), GeminiProvider)

    def test_api_key_read_from_server_config_only(self):
        with patch.dict(xammer_ai_config.config.options, {'xammer_gemini_api_key': '  abc  '}):
            self.assertEqual(xammer_ai_config.get_api_key(), 'abc')
        with patch.dict(xammer_ai_config.config.options, {'xammer_gemini_api_key': ''}):
            self.assertEqual(xammer_ai_config.get_api_key(), '')

    def test_payload_is_json_serializable(self):
        provider, session = self.provider(FakeResponse(200, ok_body()))
        provider.generate('s', [{'role': 'user', 'text': 'x'}], response_schema=RESPONSE_SCHEMA, timeout=10)
        json.dumps(session.calls[0]['json'])
