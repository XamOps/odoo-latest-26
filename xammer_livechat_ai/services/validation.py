# -*- coding: utf-8 -*-
"""Contact capture validation (server-side). Each validator returns (clean_value, error_key)."""
import re

from odoo.tools import email_normalize

FIELDS = ('name', 'email', 'phone', 'company', 'service')

_SKIP = re.compile(r'^\s*(skip|no|none|n/?a|-+|\.+|later|nothing|no thanks)\s*$', re.I)


def _clean(text):
    return re.sub(r'\s+', ' ', (text or '').strip())


def validate_name(text):
    value = _clean(text)
    if _SKIP.match(value) or not (2 <= len(value) <= 100) or not re.search(r'[^\W\d_]', value) or re.search(r'[@\d<>]', value):
        return None, 'name'
    return value, None


def validate_email(text):
    value = email_normalize(_clean(text), strict=True)
    if not value or len(value) > 254:
        return None, 'email'
    return value, None


def validate_phone(text):
    value = _clean(text)
    compact = re.sub(r'[\s().\-/]', '', value)
    if not re.fullmatch(r'\+?\d{7,15}', compact):
        return None, 'phone'
    return compact, None


def validate_company(text):
    value = _clean(text)
    if _SKIP.match(value) or not (1 <= len(value) <= 150) or '<' in value:
        return None, 'company'
    return value, None


def validate_service(text, service_names=()):
    value = _clean(text)
    names = [n for n in service_names if n]
    if value.isdigit() and names and 1 <= int(value) <= len(names):
        return names[int(value) - 1], None
    for name in names:
        if name.lower() == value.lower():
            return name, None
    if _SKIP.match(value) or not (2 <= len(value) <= 200) or '<' in value:
        return None, 'service'
    return value, None


def validate(stage, text, service_names=()):
    if stage == 'service':
        return validate_service(text, service_names)
    return {
        'name': validate_name,
        'email': validate_email,
        'phone': validate_phone,
        'company': validate_company,
    }[stage](text)


def next_missing(values):
    for f in FIELDS:
        if not (values or {}).get(f):
            return f
    return None
