# -*- coding: utf-8 -*-
"""Google Gemini provider (REST ``models.generateContent``).

Verified against Google's API reference (Gemini API, generateContent):
- POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
- authentication header ``x-goog-api-key`` (the key is never placed in the URL, so it cannot leak into access logs)
- ``systemInstruction``, ``contents[].role`` in {user, model}, ``generationConfig.responseMimeType`` /
  ``responseJsonSchema`` / ``maxOutputTokens``
- response ``candidates[].content.parts[].text``, ``promptFeedback.blockReason`` and
  ``usageMetadata.{promptTokenCount, candidatesTokenCount, thoughtsTokenCount, totalTokenCount}``
Sampling parameters (temperature, topP, topK) are not sent: Gemini 3.6+ ignores them.
"""
import logging
import time

import requests

from .base import AiProvider, ProviderError, ProviderResult, Usage

_logger = logging.getLogger(__name__)

API_BASE = 'https://generativelanguage.googleapis.com/v1beta'
CONNECT_TIMEOUT = 3.0
MAX_OUTPUT_TOKENS = 2048
_MODEL_CHARS = set('abcdefghijklmnopqrstuvwxyz0123456789-._')


class GeminiProvider(AiProvider):
    code = 'gemini'

    def __init__(self, api_key, model, api_base=API_BASE, session=None):
        if not api_key:
            raise ProviderError('config_error', 'Gemini API key is not configured')
        model = (model or '').strip()
        if not model or not set(model.lower()) <= _MODEL_CHARS:
            raise ProviderError('config_error', 'Invalid Gemini model name')
        self._api_key = api_key
        self.model = model
        self.api_base = api_base.rstrip('/')
        self._http = session or requests

    def __repr__(self):  # never show the key
        return '<GeminiProvider model=%s>' % self.model

    # ------------------------------------------------------------------
    def _payload(self, system, contents, response_schema):
        config = {'maxOutputTokens': MAX_OUTPUT_TOKENS}
        if response_schema:
            config['responseMimeType'] = 'application/json'
            config['responseJsonSchema'] = response_schema
        return {
            'systemInstruction': {'parts': [{'text': system}]},
            'contents': [
                {'role': 'model' if c['role'] == 'assistant' else 'user', 'parts': [{'text': c['text']}]}
                for c in contents
            ],
            'generationConfig': config,
        }

    def _post(self, payload, timeout):
        url = '%s/models/%s:generateContent' % (self.api_base, self.model)
        headers = {'x-goog-api-key': self._api_key, 'Content-Type': 'application/json'}
        try:
            return self._http.post(url, json=payload, headers=headers, timeout=(min(CONNECT_TIMEOUT, timeout), timeout))
        except requests.exceptions.Timeout:
            raise ProviderError('timeout', 'Gemini request timed out') from None
        except requests.exceptions.RequestException as exc:
            # The exception text can contain the URL but never the key (it is only in a header)
            raise ProviderError('network_error', 'Network error: %s' % type(exc).__name__) from None

    @staticmethod
    def _error_from_response(resp):
        status = resp.status_code
        reason = ''
        try:
            err = (resp.json() or {}).get('error') or {}
            reason = err.get('status') or ''
            for detail in err.get('details') or []:
                if isinstance(detail, dict) and detail.get('reason'):
                    reason = detail['reason']
        except ValueError:
            pass
        retry_after = resp.headers.get('Retry-After')
        try:
            retry_after = int(retry_after) if retry_after else None
        except ValueError:
            retry_after = None
        if status == 429:
            return ProviderError('rate_limited', 'Gemini rate limit (429)', status, retry_after)
        if status in (401, 403) or reason in ('API_KEY_INVALID', 'PERMISSION_DENIED', 'UNAUTHENTICATED'):
            return ProviderError('config_error', 'Gemini rejected the credentials (%s %s)' % (status, reason or ''), status)
        if status == 404:
            return ProviderError('config_error', 'Gemini model not found (404)', status)
        if status == 400:
            return ProviderError('config_error', 'Gemini rejected the request (400 %s)' % reason, status)
        if status == 504:
            return ProviderError('timeout', 'Gemini deadline exceeded (504)', status)
        return ProviderError('provider_error', 'Gemini error (%s %s)' % (status, reason), status)

    @staticmethod
    def _parse(data, model):
        if not isinstance(data, dict):
            raise ProviderError('invalid_response', 'Unexpected Gemini response')
        if (data.get('promptFeedback') or {}).get('blockReason'):
            raise ProviderError('empty', 'Prompt blocked (%s)' % data['promptFeedback']['blockReason'])
        candidates = data.get('candidates') or []
        if not candidates or not isinstance(candidates[0], dict):
            raise ProviderError('empty', 'Gemini returned no candidates')
        parts = ((candidates[0].get('content') or {}).get('parts')) or []
        # thought parts (thinking models) are excluded from the answer
        text = ''.join(p.get('text', '') for p in parts if isinstance(p, dict) and not p.get('thought'))
        if not text.strip():
            raise ProviderError('empty', 'Gemini returned an empty answer (%s)' % candidates[0].get('finishReason', ''))
        meta = data.get('usageMetadata') or {}
        prompt_tokens = int(meta.get('promptTokenCount') or 0)
        output_tokens = int(meta.get('candidatesTokenCount') or 0) + int(meta.get('thoughtsTokenCount') or 0)
        total = int(meta.get('totalTokenCount') or (prompt_tokens + output_tokens))
        return ProviderResult(
            text=text, model=data.get('modelVersion') or model,
            usage=Usage(prompt_tokens=prompt_tokens, output_tokens=output_tokens, total_tokens=total),
        )

    # ------------------------------------------------------------------
    def generate(self, system, contents, response_schema=None, timeout=20.0):
        deadline = time.monotonic() + timeout
        payload = self._payload(system, contents, response_schema)
        attempt = 0
        while True:
            attempt += 1
            remaining = deadline - time.monotonic()
            if remaining <= 0.5:
                raise ProviderError('timeout', 'Gemini request timed out')
            try:
                resp = self._post(payload, remaining)
                if resp.status_code != 200:
                    raise self._error_from_response(resp)
                try:
                    data = resp.json()
                except ValueError:
                    raise ProviderError('invalid_response', 'Gemini returned non-JSON content') from None
                return self._parse(data, self.model)
            except ProviderError as err:
                # One retry for transient server/network errors when enough budget is left.
                # Never retried: rate limits (would make them worse), credentials, timeouts.
                if attempt == 1 and err.code in ('provider_error', 'network_error') and deadline - time.monotonic() > 5:
                    _logger.info('Gemini transient error (%s), retrying once', err.code)
                    continue
                raise
