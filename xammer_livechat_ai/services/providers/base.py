# -*- coding: utf-8 -*-
"""Provider-independent contract used by the AI service."""
from dataclasses import dataclass, field

#: Error codes shared by every provider. Stored on xammer.ai.turn.status.
ERROR_CODES = ('timeout', 'rate_limited', 'provider_error', 'network_error', 'config_error', 'empty', 'invalid_response')


class ProviderError(Exception):
    """Raised by providers. ``code`` is one of ERROR_CODES; ``message`` is safe to log (never contains secrets)."""

    def __init__(self, code, message='', http_status=None, retry_after=None):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.http_status = http_status
        self.retry_after = retry_after


@dataclass
class Usage:
    prompt_tokens: int = 0
    output_tokens: int = 0  # response + thinking tokens (both billed as output)
    total_tokens: int = 0


@dataclass
class ProviderResult:
    text: str
    model: str
    usage: Usage = field(default_factory=Usage)


class AiProvider:
    """Interface. ``contents`` is a list of {'role': 'user'|'assistant', 'text': str} in chronological order."""

    code = None

    def generate(self, system, contents, response_schema=None, timeout=20.0):
        raise NotImplementedError
