# -*- coding: utf-8 -*-
"""Public careers API for the React xammer.com website.

Everything here runs for anonymous visitors. Records are read with sudo() but only through
``hr.job._xammer_visible_domain()`` and only the fields serialized below leave the server.
"""
import html
import logging
import math
import re
from datetime import timedelta
from functools import wraps

from odoo import fields, http
from odoo.http import request
from odoo.tools import html_sanitize

from ..models import config
from .checks import CheckError, validate_fields, validate_resume, verify_captcha

_logger = logging.getLogger(__name__)

API = '/api/v1/jobs'
MAX_REQUEST_BYTES = 12 * 1024 * 1024  # hard cap before Odoo parses the upload
MAX_RESUME_MB = 10
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
MAX_QUERY = 100
SUMMARY_LENGTH = 220


class ApiError(Exception):
    def __init__(self, code, message, status, fields=None, headers=None):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.fields, self.headers = fields or {}, headers or []


def _plain_text(markup):
    """Sanitized HTML -> one line of text for list previews (tags become spaces)."""
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', str(markup or ''))).split())


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')[:80] or 'job'


def api_endpoint(cache=False):
    """Common behaviour: CORS, preflight, JSON envelope, cache headers, error mapping."""
    def decorator(func):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            if request.httprequest.method == 'OPTIONS':
                return self._preflight()
            try:
                data, meta, status = func(self, *args, **kwargs)
                payload = {'success': True, 'data': data}
                if meta is not None:
                    payload['meta'] = meta
                return self._respond(payload, status, cache=cache)
            except (ApiError, CheckError) as error:
                payload = {'success': False, 'error': {'code': error.code, 'message': error.message}}
                if error.fields:
                    payload['error']['fields'] = error.fields
                return self._respond(payload, error.status, extra=getattr(error, 'headers', None))
            except Exception:  # noqa: BLE001 - never leak details to the public
                _logger.exception("Careers API: unexpected error on %s", request.httprequest.path)
                request.env.cr.rollback()
                return self._respond({'success': False, 'error': {
                    'code': 'server_error',
                    'message': request.env._("Something went wrong. Please try again later."),
                }}, 500)
        return wrapper
    return decorator


class XammerCareersApi(http.Controller):

    # ------------------------------------------------------------------ plumbing
    def _env(self):
        return request.env

    def _allowed_origin(self):
        origin = (request.httprequest.headers.get('Origin') or '').rstrip('/')
        return origin if origin and origin in config.get_list(request.env, 'allowed_origins') else None

    def _cors_headers(self):
        origin = self._allowed_origin()
        headers = [('Vary', 'Origin')]
        if origin:
            headers += [
                ('Access-Control-Allow-Origin', origin),
                ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'),
                ('Access-Control-Allow-Headers', 'Content-Type'),
                ('Access-Control-Max-Age', '600'),
            ]
        return headers

    def _respond(self, payload, status=200, cache=False, extra=None):
        max_age = config.get_int(request.env, 'cache_max_age')
        headers = self._cors_headers() + [
            ('Cache-Control', 'public, max-age=%d' % max_age if cache and status == 200 else 'no-store'),
            ('X-Content-Type-Options', 'nosniff'),
        ] + list(extra or [])
        return request.make_json_response(payload, headers=headers, status=status)

    def _preflight(self):
        if not self._allowed_origin():
            return request.make_response('', headers=[('Vary', 'Origin')], status=403)
        return request.make_response('', headers=self._cors_headers(), status=204)

    def _client_ip(self):
        # Behind nginx this is the visitor's address only with proxy_mode = True in odoo.conf.
        return request.httprequest.remote_addr or ''

    # ------------------------------------------------------------------ data
    def _jobs(self):
        return request.env['hr.job'].sudo().with_context(active_test=True)

    def _visible_job(self, job_id):
        job = self._jobs().search(self._jobs()._xammer_visible_domain() + [('id', '=', job_id)], limit=1)
        if not job:
            raise ApiError('not_found', request.env._("This job is not available."), 404)
        return job

    def _serialize(self, job, full=False):
        description = html_sanitize(job.description or '', sanitize_attributes=True, sanitize_style=True,
                                    strip_style=True, strip_classes=True) or ''
        data = {
            'id': job.id,
            'slug': '%s-%d' % (_slug(job.name), job.id),
            'title': job.name,
            'department': {'id': job.department_id.id, 'name': job.department_id.name} if job.department_id else None,
            'location': job._xammer_location_label() or None,
            'employment_type': ({'id': job.contract_type_id.id, 'name': job.contract_type_id.name}
                                if job.contract_type_id else None),
            'experience': job.xammer_experience or None,
            'summary': _plain_text(description)[:SUMMARY_LENGTH],
            'published_date': fields.Date.to_string(job.xammer_published_date) if job.xammer_published_date else None,
            'deadline': fields.Date.to_string(job.xammer_deadline) if job.xammer_deadline else None,
        }
        if full:
            data['description'] = str(description)
        return data

    def _int_arg(self, name, default=None, minimum=1, maximum=None):
        raw = request.httprequest.args.get(name)
        if raw in (None, ''):
            return default
        if not raw.isdigit():
            raise ApiError('invalid_parameter', request.env._("Invalid '%s' parameter.", name), 400)
        value = int(raw)
        if value < minimum or (maximum and value > maximum):
            raise ApiError('invalid_parameter', request.env._("Invalid '%s' parameter.", name), 400)
        return value

    # ------------------------------------------------------------------ read endpoints
    @http.route(API, type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False, save_session=False)
    @api_endpoint(cache=True)
    def list_jobs(self, **kwargs):
        Jobs = self._jobs()
        domain = Jobs._xammer_visible_domain()
        department_id = self._int_arg('department_id')
        employment_type_id = self._int_arg('employment_type_id')
        page = self._int_arg('page', 1, maximum=10000)
        limit = self._int_arg('limit', DEFAULT_PAGE_SIZE, maximum=MAX_PAGE_SIZE)
        if department_id:
            domain.append(('department_id', '=', department_id))
        if employment_type_id:
            domain.append(('contract_type_id', '=', employment_type_id))
        query = (request.httprequest.args.get('q') or '').strip()
        if len(query) > MAX_QUERY:
            raise ApiError('invalid_parameter', request.env._("Invalid 'q' parameter."), 400)
        if query:
            domain += ['|', ('name', 'ilike', query), ('department_id.name', 'ilike', query)]
        location = (request.httprequest.args.get('location') or '').strip()
        jobs = Jobs.search(domain, order='xammer_published_date desc, sequence, id desc')
        if location:
            jobs = jobs.filtered(lambda job: job._xammer_location_label().lower() == location.lower())
        total = len(jobs)
        pages = max(1, math.ceil(total / limit))
        page_jobs = jobs[(page - 1) * limit: page * limit]
        meta = {'total': total, 'page': page, 'limit': limit, 'pages': pages}
        return [self._serialize(job) for job in page_jobs], meta, 200

    @http.route(API + '/<int:job_id>', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False,
                save_session=False)
    @api_endpoint(cache=True)
    def get_job(self, job_id, **kwargs):
        return self._serialize(self._visible_job(job_id), full=True), None, 200

    @http.route(API + '/departments', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False,
                save_session=False)
    @api_endpoint(cache=True)
    def departments(self, **kwargs):
        groups = self._jobs()._read_group(self._jobs()._xammer_visible_domain() + [('department_id', '!=', False)],
                                          ['department_id'], ['__count'])
        data = sorted(({'id': department.id, 'name': department.name, 'job_count': count}
                       for department, count in groups), key=lambda item: item['name'].lower())
        return data, None, 200

    @http.route(API + '/employment-types', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False,
                save_session=False)
    @api_endpoint(cache=True)
    def employment_types(self, **kwargs):
        groups = self._jobs()._read_group(self._jobs()._xammer_visible_domain() + [('contract_type_id', '!=', False)],
                                          ['contract_type_id'], ['__count'])
        data = sorted(({'id': kind.id, 'name': kind.name, 'job_count': count} for kind, count in groups),
                      key=lambda item: item['name'].lower())
        return data, None, 200

    @http.route(API + '/locations', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False,
                save_session=False)
    @api_endpoint(cache=True)
    def locations(self, **kwargs):
        counts = {}
        for job in self._jobs().search(self._jobs()._xammer_visible_domain()):
            label = job._xammer_location_label()
            if label:
                counts[label] = counts.get(label, 0) + 1
        data = [{'name': name, 'job_count': count} for name, count in sorted(counts.items(), key=lambda i: i[0].lower())]
        return data, None, 200

    # ------------------------------------------------------------------ apply
    @http.route(API + '/<int:job_id>/apply', type='http', auth='public', methods=['POST', 'OPTIONS'], csrf=False,
                save_session=False, max_content_length=MAX_REQUEST_BYTES)
    @api_endpoint()
    def apply(self, job_id, **kwargs):
        env = request.env
        _ = env._
        received = {'message': _("Thank you! Your application has been received. Our team will contact you soon.")}
        # 1. Only the configured websites may submit (browsers always send Origin on a cross-site POST).
        if not self._allowed_origin():
            raise ApiError('origin_not_allowed', _("Applications are only accepted from xammer.com."), 403)
        form = request.httprequest.form
        ip = self._client_ip()
        Attempt = env['xammer.careers.attempt']
        # 2. Rate limit per visitor address, counted before any other work.
        if Attempt._too_many('ip', ip, config.get_int(env, 'rate_limit_ip_per_hour'), timedelta(hours=1)):
            raise ApiError('rate_limited', _("Too many applications. Please try again later."), 429,
                           headers=[('Retry-After', '3600')])
        # 3. Honeypot: real visitors never fill this hidden field. Answer like a success.
        if (form.get('website') or '').strip():
            _logger.info("Careers API: honeypot triggered for job %s", job_id)
            return received, None, 200
        # 4. The job must still be visible.
        job = self._visible_job(job_id)
        # 5. Validate the fields, then the per-email limit.
        values = validate_fields(env, form)
        if Attempt._too_many('email', values['email'], config.get_int(env, 'rate_limit_email_per_day'),
                             timedelta(days=1)):
            raise ApiError('rate_limited', _("Too many applications. Please try again later."), 429,
                           headers=[('Retry-After', '86400')])
        # 6. Captcha, verified by the provider on the server.
        provider = (config.get(env, 'captcha_provider') or 'turnstile').strip().lower()
        secret = config.captcha_secret(env)
        if provider != 'none' and not secret:
            _logger.error("Careers API: captcha provider '%s' has no secret configured; applications refused", provider)
            raise ApiError('service_unavailable', _("Applications are temporarily unavailable. Please try again later."), 503)
        if not verify_captcha(provider, secret, form.get('captcha_token'), ip, config.get_float(env, 'recaptcha_min_score')):
            raise ApiError('captcha_failed', _("The security check failed. Please try again."), 400)
        # 7. Resume.
        max_mb = min(config.get_int(env, 'max_resume_mb', minimum=1), MAX_RESUME_MB)
        resume = validate_resume(env, request.httprequest.files.get('resume'), max_mb * 1024 * 1024)
        # 8. Create the applicant (or log the duplicate on the existing one). Same answer either way.
        applicant, created = env['hr.applicant']._xammer_apply(
            job, values, resume, ip, config.get(env, 'privacy_policy_url'))
        _logger.info("Careers API: %s applicant %s for job %s", 'new' if created else 'duplicate', applicant.id, job.id)
        return received, None, 200
