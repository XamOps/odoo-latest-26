# -*- coding: utf-8 -*-
import hashlib
from datetime import timedelta

from odoo import api, fields, models

KEEP_DAYS = 2


class XammerCareersAttempt(models.Model):
    """One row per application attempt, keyed by a hash of the IP or the email (no personal data
    stored here). Shared by every worker, cleaned by the autovacuum."""
    _name = 'xammer.careers.attempt'
    _description = 'Careers API attempt (rate limiting)'
    _log_access = False

    key = fields.Char(required=True, index=True)
    attempted_at = fields.Datetime(required=True, index=True, default=fields.Datetime.now)

    @api.model
    def _key(self, kind, value):
        digest = hashlib.sha256(('%s:%s' % (kind, (value or '').strip().lower())).encode()).hexdigest()
        return '%s:%s' % (kind, digest)

    @api.model
    def _count(self, kind, value, window):
        since = fields.Datetime.now() - window
        return self.sudo().search_count([('key', '=', self._key(kind, value)), ('attempted_at', '>=', since)])

    @api.model
    def _record(self, kind, value):
        self.sudo().create({'key': self._key(kind, value)})

    @api.model
    def _too_many(self, kind, value, limit, window):
        """Record this attempt and say whether it goes over ``limit`` within ``window``."""
        if limit <= 0:
            return False
        over = self._count(kind, value, window) >= limit
        self._record(kind, value)
        return over

    @api.autovacuum
    def _gc_old_attempts(self):
        self.sudo().search([('attempted_at', '<', fields.Datetime.now() - timedelta(days=KEEP_DAYS))]).unlink()
