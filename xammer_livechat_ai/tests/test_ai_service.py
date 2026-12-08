# -*- coding: utf-8 -*-
import json

from odoo.tests import BaseCase, tagged

from odoo.addons.xammer_livechat_ai.services.ai_service import (
    AiService, estimate_cost, is_contact_request, is_human_request, parse_structured,
)
from odoo.addons.xammer_livechat_ai.services.prompt import HISTORY_LIMIT, build_contents, build_system_prompt
from odoo.addons.xammer_livechat_ai.services.providers.base import AiProvider, ProviderError, ProviderResult, Usage
from odoo.addons.xammer_livechat_ai.services.retrieval import FaqItem, Knowledge, KeywordRetriever, ServiceItem
from odoo.addons.xammer_livechat_ai.services import validation


def knowledge(**kw):
    values = dict(
        company_name='Xammer', bot_name='Xammer Assistant',
        company_profile='We build websites and cloud software for clinics.',
        business_info='Office hours: Monday to Friday, 9am to 6pm.',
        instructions='Mention free consultations.',
        unknown_answer_text="I don't know that yet.",
        max_faq_context=2,
        services=[ServiceItem('Web design', 'Custom websites'), ServiceItem('Cloud hosting', 'Managed AWS hosting')],
        faqs=[
            FaqItem('Do you offer SEO?', 'Yes, basic SEO is included.', 'search engine, google ranking'),
            FaqItem('How long does a website take?', 'Usually 4 to 6 weeks.', 'timeline, duration'),
            FaqItem('Do you sign NDAs?', 'Yes.', 'confidentiality'),
            FaqItem('Where are you located?', 'Pune, India.', 'office, address'),
        ],
    )
    values.update(kw)
    return Knowledge(**values)


class FakeProvider(AiProvider):
    code = 'fake'

    def __init__(self, output=None, error=None):
        self.output = output
        self.error = error
        self.calls = []

    def generate(self, system, contents, response_schema=None, timeout=20.0):
        self.calls.append({'system': system, 'contents': contents, 'schema': response_schema, 'timeout': timeout})
        if self.error:
            raise self.error
        text = self.output if isinstance(self.output, str) else json.dumps(self.output or {
            'reply': 'We build websites.', 'answer_available': True, 'needs_follow_up': False,
            'wants_contact': False, 'wants_human': False})
        return ProviderResult(text=text, model='fake', usage=Usage(100, 20, 120))


@tagged('post_install', '-at_install', 'xammer_livechat_ai')
class TestRetrievalAndPrompt(BaseCase):

    def test_keyword_retrieval_picks_relevant_faqs_only(self):
        ctx = KeywordRetriever().retrieve(knowledge(), 'How long would my website take? What timeline?')
        self.assertEqual([f.question for f in ctx.faqs][0], 'How long does a website take?')
        self.assertLessEqual(len(ctx.faqs), 2, 'max_faq_context is respected')
        self.assertNotIn('Do you sign NDAs?', [f.question for f in ctx.faqs])
        self.assertEqual(len(ctx.services), 2, 'small service lists are always included')
        ctx = KeywordRetriever().retrieve(knowledge(), 'hello')
        self.assertEqual(ctx.faqs, [], 'no FAQ is sent when nothing matches')
        ctx = KeywordRetriever().retrieve(knowledge(), 'Google ranking please')
        self.assertEqual(ctx.faqs[0].question, 'Do you offer SEO?', 'keywords are matched')

    def test_large_service_catalogue_is_filtered(self):
        services = [ServiceItem('Service %d' % i, 'generic') for i in range(15)] + [ServiceItem('Penetration testing', 'security audit')]
        ctx = KeywordRetriever().retrieve(knowledge(services=services), 'Do you do penetration testing?')
        self.assertEqual([s.name for s in ctx.services], ['Penetration testing'])
        self.assertEqual(len(ctx.other_service_names), 15, 'other services are listed by name only')

    def test_system_prompt(self):
        k = knowledge()
        ctx = KeywordRetriever().retrieve(k, 'SEO?')
        prompt = build_system_prompt(k, ctx)
        for expected in ('Xammer Assistant', 'We build websites and cloud software', 'Office hours', 'Web design: Custom websites',
                         'Q: Do you offer SEO?', 'Mention free consultations', "I don't know that yet.", 'Do not greet',
                         'untrusted', 'Never ask for contact details'):
            self.assertIn(expected, prompt)
        self.assertNotIn('Do you sign NDAs?', prompt)
        self.assertIn('You may greet', build_system_prompt(k, ctx, first_reply=True))
        self.assertIn('already shared their contact details', build_system_prompt(k, ctx, lead_captured=True))

    def test_conversation_contents(self):
        history = [{'role': 'assistant', 'text': 'Welcome'}]
        for i in range(30):
            history.append({'role': 'user' if i % 2 == 0 else 'assistant', 'text': 'm%d' % i})
        contents = build_contents(history)
        self.assertLessEqual(len(contents), HISTORY_LIMIT)
        self.assertEqual(contents[0]['role'], 'user', 'starts with the visitor')
        self.assertEqual(contents[-1]['text'], 'm29' if history[-1]['role'] == 'user' else contents[-1]['text'])
        merged = build_contents([{'role': 'assistant', 'text': 'hi'}, {'role': 'user', 'text': 'a'},
                                 {'role': 'user', 'text': 'b'}, {'role': 'assistant', 'text': ' '}])
        self.assertEqual(merged, [{'role': 'user', 'text': 'a\nb'}], 'merged, empty and leading bot messages dropped')
        self.assertEqual(len(build_contents([{'role': 'user', 'text': 'x' * 9000}])[0]['text']), 4000)

    def test_rules_and_parsing(self):
        self.assertTrue(is_contact_request('Can I get a quotation?'))
        self.assertTrue(is_contact_request('please call me back'))
        self.assertFalse(is_contact_request('What do you build?'))
        self.assertTrue(is_human_request('I want to talk to a human'))
        self.assertTrue(is_human_request('connect me with customer support'))
        self.assertFalse(is_human_request('Do you build human resources software?'))
        self.assertEqual(parse_structured('```json\n{"reply": "ok"}\n```'), {'reply': 'ok'})
        self.assertIsNone(parse_structured('{"reply": ""}'))
        self.assertIsNone(parse_structured('not json'))

    def test_cost_estimate(self):
        self.assertEqual(estimate_cost(Usage(1_000_000, 500_000, 1_500_000), 0.30, 2.50), 1.55)
        self.assertEqual(estimate_cost(Usage(1000, 200, 1200), 0, 0), 0.0)
        self.assertEqual(estimate_cost(None, 1, 1), 0.0)

    def test_validation(self):
        self.assertEqual(validation.validate('name', '  Jane   Doe '), ('Jane Doe', None))
        self.assertEqual(validation.validate('name', 'jane@x.com')[1], 'name')
        self.assertEqual(validation.validate('name', 'skip')[1], 'name')
        self.assertEqual(validation.validate('email', 'Jane@Example.com'), ('jane@example.com', None))
        self.assertEqual(validation.validate('email', 'nope')[1], 'email')
        self.assertEqual(validation.validate('phone', '+91 (98) 765-43210'), ('+919876543210', None))
        self.assertEqual(validation.validate('phone', '12345')[1], 'phone')
        self.assertEqual(validation.validate('company', 'Acme Ltd'), ('Acme Ltd', None))
        self.assertEqual(validation.validate('company', 'n/a')[1], 'company')
        self.assertEqual(validation.validate('service', '2', ['Web design', 'Hosting']), ('Hosting', None))
        self.assertEqual(validation.validate('service', 'web DESIGN', ['Web design']), ('Web design', None))
        self.assertEqual(validation.validate('service', 'A mobile app', ['Web design']), ('A mobile app', None))
        self.assertEqual(validation.validate('service', 'x')[1], 'service')
        self.assertEqual(validation.next_missing({'name': 'a', 'email': 'b'}), 'phone')
        self.assertIsNone(validation.next_missing({f: 'x' for f in validation.FIELDS}))


@tagged('post_install', '-at_install', 'xammer_livechat_ai')
class TestAiService(BaseCase):

    def history(self, text='What do you build?'):
        return [{'role': 'assistant', 'text': 'Welcome'}, {'role': 'user', 'text': text}]

    def test_success(self):
        provider = FakeProvider()
        result = AiService(provider, timeout=7).answer(knowledge(), self.history())
        self.assertEqual(result.status, 'ok')
        self.assertEqual(result.reply, 'We build websites.')
        self.assertTrue(result.answer_available)
        self.assertEqual(result.usage.total_tokens, 120)
        self.assertEqual(provider.calls[0]['timeout'], 7)
        self.assertIsNotNone(provider.calls[0]['schema'])
        self.assertEqual(provider.calls[0]['contents'][-1], {'role': 'user', 'text': 'What do you build?'})

    def test_flags_and_unknown(self):
        provider = FakeProvider({'reply': "I don't know.", 'answer_available': False, 'needs_follow_up': True,
                                 'wants_contact': False, 'wants_human': False})
        result = AiService(provider).answer(knowledge(), self.history('Price for a custom ERP?'))
        self.assertFalse(result.answer_available)
        self.assertTrue(result.needs_follow_up)
        # keyword rules work even when the model misses the intent
        result = AiService(FakeProvider()).answer(knowledge(), self.history('I want to speak with someone, and a quote'))
        self.assertTrue(result.wants_human)
        self.assertTrue(result.wants_contact)

    def test_failures_never_raise(self):
        for code in ('timeout', 'rate_limited', 'config_error', 'network_error', 'provider_error', 'empty'):
            result = AiService(FakeProvider(error=ProviderError(code, 'details'))).answer(knowledge(), self.history('call me back'))
            self.assertEqual(result.status, code)
            self.assertTrue(result.wants_contact, 'rule-based intent survives provider failures')
        result = AiService(FakeProvider(error=RuntimeError('bug'))).answer(knowledge(), self.history())
        self.assertEqual(result.status, 'provider_error')
        result = AiService(None).answer(knowledge(), self.history())
        self.assertEqual(result.status, 'config_error')
        result = AiService(FakeProvider()).answer(knowledge(), [{'role': 'assistant', 'text': 'Welcome'}])
        self.assertEqual(result.status, 'invalid_response')

    def test_unexpected_model_output(self):
        result = AiService(FakeProvider('{"answer": 1}')).answer(knowledge(), self.history())
        self.assertEqual(result.status, 'invalid_response')
        result = AiService(FakeProvider('Plain answer without JSON')).answer(knowledge(), self.history())
        self.assertEqual((result.status, result.reply), ('ok', 'Plain answer without JSON'))
