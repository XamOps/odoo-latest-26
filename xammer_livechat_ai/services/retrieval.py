# -*- coding: utf-8 -*-
"""Knowledge retrieval.

Phase 1: keyword overlap. ``KeywordRetriever.retrieve`` is the only entry point used by the AI service,
so an embeddings/RAG retriever can replace it later by implementing the same method.
"""
import re
import unicodedata
from dataclasses import dataclass, field

STOPWORDS = frozenset("""
a an and are as at be but by can could do does for from had has have how i if in into is it its me my
of on or our please so than that the their them then there these they this to us was we what when where
which who why will with would you your yours about any some get need want tell know hello hi hey thanks
""".split())

#: Services are always all included up to this count; above it only matching ones plus the name list.
MAX_FULL_SERVICES = 10


@dataclass
class ServiceItem:
    name: str
    description: str = ''


@dataclass
class FaqItem:
    question: str
    answer: str
    keywords: str = ''


@dataclass
class Knowledge:
    """Snapshot of an xammer.ai.profile, decoupled from the ORM."""
    company_name: str = ''
    bot_name: str = 'Assistant'
    company_profile: str = ''
    business_info: str = ''
    instructions: str = ''
    response_style: str = 'concise'
    unknown_answer_text: str = ''
    max_faq_context: int = 5
    services: list = field(default_factory=list)
    faqs: list = field(default_factory=list)


def _fold(text):
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


def tokenize(text):
    """Lower-case word stems (very light): accents folded, stopwords and short words removed, plural 's' dropped."""
    words = re.findall(r'[a-z0-9]+', _fold(text))
    out = set()
    for w in words:
        if len(w) < 3 or w in STOPWORDS:
            continue
        if len(w) > 4 and w.endswith('s') and not w.endswith('ss'):
            w = w[:-1]
        out.add(w)
    return out


def score(query_tokens, *texts, weights=None):
    weights = weights or [1.0] * len(texts)
    total = 0.0
    for text, weight in zip(texts, weights):
        total += weight * len(query_tokens & tokenize(text))
    return total


@dataclass
class RetrievedContext:
    services: list
    other_service_names: list
    faqs: list


class KeywordRetriever:
    def retrieve(self, knowledge, query):
        q = tokenize(query)
        services = list(knowledge.services)
        if len(services) <= MAX_FULL_SERVICES:
            chosen, others = services, []
        else:
            ranked = sorted(services, key=lambda s: -score(q, s.name, s.description, weights=[2, 1]))
            chosen = [s for s in ranked if score(q, s.name, s.description) > 0][:MAX_FULL_SERVICES]
            others = [s.name for s in services if s not in chosen]
        scored = []
        for index, faq in enumerate(knowledge.faqs):
            value = score(q, faq.question, faq.keywords, faq.answer, weights=[2, 3, 1])
            if value > 0:
                scored.append((-value, index, faq))
        faqs = [faq for _v, _i, faq in sorted(scored)][: max(0, knowledge.max_faq_context)]
        return RetrievedContext(services=chosen, other_service_names=others, faqs=faqs)
