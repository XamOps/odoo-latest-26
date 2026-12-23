# -*- coding: utf-8 -*-
"""Server-side checks of the application form. The React checks are only for convenience."""
import io
import logging
import re
import unicodedata
import zipfile
from urllib.parse import urlparse

import requests

from odoo.tools import email_normalize

_logger = logging.getLogger(__name__)

MAX_LENGTHS = {'name': 100, 'email': 120, 'phone': 30, 'linkedin_url': 200, 'cover_letter': 5000}
PHONE_RE = re.compile(r'^\+?[0-9 ().-]{7,25}$')
NAME_RE = re.compile(r"^[^\x00-\x1f<>{}\[\]\\/=@#$%^*_|~`]+$")
TRUE_VALUES = ('1', 'true', 'yes', 'on')

# extension -> (mimetype, file signature check)
RESUME_TYPES = {
    'pdf': 'application/pdf',
    'doc': 'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}
OLE_SIGNATURE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'

CAPTCHA_ENDPOINTS = {
    'turnstile': 'https://challenges.cloudflare.com/turnstile/v0/siteverify',
    'recaptcha': 'https://www.google.com/recaptcha/api/siteverify',
}
CAPTCHA_TIMEOUT = (4, 8)


class CheckError(Exception):
    """A user-facing validation problem."""

    def __init__(self, code, message, status=400, fields=None):
        super().__init__(message)
        self.code, self.message, self.status, self.fields = code, message, status, fields or {}


def _text(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        return None
    return value.strip()


def validate_fields(env, form):
    """Return clean values or raise CheckError('validation_error') listing every bad field."""
    _ = env._
    errors, values = {}, {}
    for name in ('name', 'email', 'phone', 'linkedin_url', 'cover_letter'):
        text = _text(form.get(name))
        if text is None:
            errors[name] = _("Invalid value.")
            continue
        if len(text) > MAX_LENGTHS[name]:
            errors[name] = _("Must be %s characters or fewer.", MAX_LENGTHS[name])
            continue
        values[name] = text

    if 'name' not in errors:
        if len(values['name']) < 2:
            errors['name'] = _("Please enter your full name.")
        elif not NAME_RE.match(values['name']):
            errors['name'] = _("The name contains characters that are not allowed.")
    if 'email' not in errors:
        normalized = email_normalize(values['email'], strict=True) if values['email'] else False
        if not normalized:
            errors['email'] = _("Please enter a valid email address.")
        else:
            values['email'] = normalized
    if 'phone' not in errors:
        digits = re.sub(r'\D', '', values['phone'])
        if not PHONE_RE.match(values['phone']) or not 7 <= len(digits) <= 15:
            errors['phone'] = _("Please enter a valid phone number, e.g. +91 98765 43210.")
    if 'linkedin_url' not in errors and values['linkedin_url']:
        parsed = urlparse(values['linkedin_url'])
        host = (parsed.hostname or '').lower()
        if parsed.scheme not in ('http', 'https') or not (host == 'linkedin.com' or host.endswith('.linkedin.com')):
            errors['linkedin_url'] = _("Please enter a LinkedIn profile URL (https://www.linkedin.com/in/...).")
    consent = _text(form.get('consent'))
    if not consent or consent.lower() not in TRUE_VALUES:
        errors['consent'] = _("Please accept the privacy policy to apply.")
    if errors:
        raise CheckError('validation_error', _("Please correct the highlighted fields."), 422, errors)
    return values


def _safe_filename(filename, extension):
    stem = filename.rsplit('.', 1)[0] if '.' in filename else filename
    stem = unicodedata.normalize('NFKD', stem).encode('ascii', 'ignore').decode()
    stem = re.sub(r'[^A-Za-z0-9._ -]+', '', stem).strip(' ._-')[:80] or 'resume'
    return '%s.%s' % (stem, extension)


def _signature_matches(extension, content):
    if extension == 'pdf':
        return content[:5] == b'%PDF-'
    if extension == 'doc':
        return content[:8] == OLE_SIGNATURE
    if extension == 'docx':
        if content[:4] != b'PK\x03\x04':
            return False
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, ValueError):
            return False
        return '[Content_Types].xml' in names and 'word/document.xml' in names
    return False


def validate_resume(env, upload, max_bytes):
    """Return ``(filename, mimetype, content)`` or raise CheckError (field 'resume')."""
    _ = env._

    def fail(message, status=422):
        raise CheckError('validation_error', _("Please correct the highlighted fields."), status, {'resume': message})

    if upload is None or not getattr(upload, 'filename', None):
        fail(_("Please attach your resume (PDF, DOC or DOCX)."))
    filename = upload.filename.replace('\\', '/').rsplit('/', 1)[-1]
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension not in RESUME_TYPES:
        fail(_("Only PDF, DOC or DOCX files are accepted."))
    content = upload.read(max_bytes + 1)
    if len(content) > max_bytes:
        fail(_("The resume must be %s MB or smaller.", max_bytes // (1024 * 1024)), 413)
    if not content:
        fail(_("The resume file is empty."))
    if not _signature_matches(extension, content):
        fail(_("This file is not a valid %s document.", extension.upper()))
    return _safe_filename(filename, extension), RESUME_TYPES[extension], content


def verify_captcha(provider, secret, token, client_ip, min_score=0.5):
    """True when the captcha provider confirms the token. Network failures count as failures."""
    if provider == 'none':
        return True
    endpoint = CAPTCHA_ENDPOINTS.get(provider)
    if not endpoint or not secret or not token or not isinstance(token, str) or len(token) > 4096:
        return False
    try:
        response = requests.post(endpoint, data={'secret': secret, 'response': token, 'remoteip': client_ip},
                                 timeout=CAPTCHA_TIMEOUT)
        result = response.json()
    except (requests.RequestException, ValueError):
        _logger.warning("Careers API: captcha verification unavailable (%s)", provider)
        return False
    if not result.get('success'):
        return False
    if provider == 'recaptcha' and 'score' in result:
        return float(result.get('score') or 0) >= min_score
    return True
