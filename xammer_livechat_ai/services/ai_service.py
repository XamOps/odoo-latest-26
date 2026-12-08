# -*- coding: utf-8 -*-
"""One AI turn: retrieve knowledge, build the prompt, call the provider, parse the structured answer.

Never raises: every failure becomes a TurnResult with ``status != 'ok'`` and a safe ``error_message``.
The model only returns text and flags. Odoo decides every action (no tool calling).
"""
import json
import logging
import re
import time
from dataclasses import dataclass

from .prompt import RESPONSE_SCHEMA, build_contents, build_system_prompt
from .providers.base import ProviderError, Usage
from .retrieval import KeywordRetriever

_logger = logging.getLogger(__name__)

#: Wording that means "a person should contact me", independent of the model.
CONTACT_RE = re.compile(
    r'\b(quote|quotation|estimate|pricing for|call ?back|call me|give me a call|phone call|consultation|consult|'
    r'book (a )?(call|meeting|demo)|meeting|demo|proposal|get in touch|contact (me|you|your team|the team|sales))\b',
    re.I,
)
HUMAN_RE = re.compile(
    r'\b(human(?! resources)|real person|live (agent|person)|human agent|representative|operator|'
    r'(talk|speak|chat) (to|with) (someone|somebody|a person|a human|an agent|your team|the team|support|sales)|'
    r'customer (support|service))\b',
    re.I,
)


def is_contact_request(text):
    return bool(CONTACT_RE.search(text or ''))


def is_human_request(text):
    return bool(HUMAN_RE.search(text or ''))


@dataclass
class TurnResult:
    status: str  # ok | timeout | rate_limited | provider_error | network_error | config_error | empty | invalid_response
    reply: str = ''
    answer_available: bool = None
    needs_follow_up: bool = False
    wants_contact: bool = False
    wants_human: bool = False
    model: str = ''
    usage: Usage = None
    latency_ms: int = 0
    error_message: str = ''

    @property
    def ok(self):
        return self.status == 'ok'


def parse_structured(text):
    """Parse the model's JSON answer. Tolerates ```json fences. Returns None when unusable."""
    cleaned = re.sub(r'^```(?:json)?\s*|\s*```$', '', (text or '').strip(), flags=re.I)
    try:
        data = json.loads(cleaned)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get('reply'), str) or not data['reply'].strip():
        return None
    return data


def estimate_cost(usage, price_input_per_1m, price_output_per_1m):
    if not usage:
        return 0.0
    return round(
        (usage.prompt_tokens * (price_input_per_1m or 0.0) + usage.output_tokens * (price_output_per_1m or 0.0)) / 1_000_000,
        6,
    )


class AiService:
    def __init__(self, provider, retriever=None, timeout=20.0):
        self.provider = provider
        self.retriever = retriever or KeywordRetriever()
        self.timeout = timeout

    def answer(self, knowledge, history, lead_captured=False):
        """``history``: chronological [{'role': 'user'|'assistant', 'text'}], the visitor's latest message last."""
        started = time.monotonic()
        latest = next((h['text'] for h in reversed(history) if h['role'] == 'user'), '')
        rule_contact = is_contact_request(latest)
        rule_human = is_human_request(latest)
        contents = build_contents(history)

        def done(**kw):
            kw.setdefault('latency_ms', int((time.monotonic() - started) * 1000))
            return TurnResult(**kw)

        if not contents:
            return done(status='invalid_response', error_message='No visitor message to answer')
        if self.provider is None:
            return done(status='config_error', error_message='AI provider is not configured',
                        wants_contact=rule_contact, wants_human=rule_human)
        system = build_system_prompt(
            knowledge,
            self.retriever.retrieve(knowledge, latest),
            first_reply=not any(h['role'] == 'assistant' for h in history[:-1]),
            lead_captured=lead_captured,
        )
        try:
            result = self.provider.generate(system, contents, response_schema=RESPONSE_SCHEMA, timeout=self.timeout)
        except ProviderError as err:
            _logger.warning('Xammer AI provider error: %s', err.message)
            return done(status=err.code, error_message=err.message[:500],
                        wants_contact=rule_contact, wants_human=rule_human)
        except Exception as err:  # never break the chat on an unexpected provider bug
            _logger.exception('Xammer AI unexpected provider failure')
            return done(status='provider_error', error_message='Unexpected error: %s' % type(err).__name__,
                        wants_contact=rule_contact, wants_human=rule_human)
        data = parse_structured(result.text)
        if data is None:
            # Not JSON: use the raw text only if it looks like a plain answer, otherwise fail safely.
            raw = (result.text or '').strip()
            if raw and not raw.startswith(('{', '[')):
                return done(status='ok', reply=raw[:2000], model=result.model, usage=result.usage,
                            wants_contact=rule_contact, wants_human=rule_human)
            return done(status='invalid_response', model=result.model, usage=result.usage,
                        error_message='Model returned an unusable answer',
                        wants_contact=rule_contact, wants_human=rule_human)
        answer_available = data.get('answer_available')
        return done(
            status='ok',
            reply=data['reply'].strip()[:2000],
            answer_available=answer_available if isinstance(answer_available, bool) else None,
            needs_follow_up=data.get('needs_follow_up') is True and answer_available is False,
            wants_contact=data.get('wants_contact') is True or rule_contact,
            wants_human=data.get('wants_human') is True or rule_human,
            model=result.model,
            usage=result.usage,
        )
