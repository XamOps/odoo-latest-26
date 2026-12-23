# -*- coding: utf-8 -*-
"""Settings of the careers API, all stored as system parameters (Settings > Technical > System
Parameters, prefix ``xammer_recruitment_api.``). Secrets may instead live in odoo.conf."""
from odoo.tools import config as odoo_config

PREFIX = 'xammer_recruitment_api.'
DEFAULTS = {
    'allowed_origins': 'https://xammer.com,https://www.xammer.com',
    'captcha_provider': 'turnstile',         # turnstile | recaptcha | none (testing only)
    'captcha_secret': '',                    # or odoo.conf: xammer_careers_captcha_secret
    'recaptcha_min_score': '0.5',
    'max_resume_mb': '5',
    'rate_limit_ip_per_hour': '10',
    'rate_limit_email_per_day': '5',
    'cache_max_age': '60',
    'privacy_policy_url': 'https://xammer.com/privacy-policy',
    'company_ids': '',                       # comma separated company ids; empty = all companies
    'timezone': 'Asia/Kolkata',
}
SECRET_CONF_OPTION = 'xammer_careers_captcha_secret'


def get(env, key):
    value = env['ir.config_parameter'].sudo().get_param(PREFIX + key)
    return DEFAULTS[key] if value in (None, False) else value


def get_int(env, key, minimum=0):
    try:
        return max(minimum, int(get(env, key)))
    except (TypeError, ValueError):
        return max(minimum, int(DEFAULTS[key]))


def get_float(env, key):
    try:
        return float(get(env, key))
    except (TypeError, ValueError):
        return float(DEFAULTS[key])


def get_list(env, key):
    return [item.strip().rstrip('/') for item in (get(env, key) or '').split(',') if item.strip()]


def get_ids(env, key):
    return [int(item) for item in get_list(env, key) if item.isdigit()]


def captcha_secret(env):
    secret = odoo_config.get(SECRET_CONF_OPTION)
    if isinstance(secret, str) and secret.strip():
        return secret.strip()
    return (get(env, 'captcha_secret') or '').strip()
