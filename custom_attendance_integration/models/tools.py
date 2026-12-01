# -*- coding: utf-8 -*-
"""Small, framework-independent helpers shared by the synchronization services."""
from datetime import datetime

import pytz

DUMMY_ENDPOINT = '/custom_attendance/api/v1/dummy/attendance'

ALLOWED_EXTERNAL_SOURCES = ('biometric', 'api')

DATETIME_FORMATS = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M')


class InvalidAttendanceRecord(ValueError):
    """Raised when an external attendance row cannot be accepted."""


def local_to_utc_naive(dt, tz_name):
    """Convert a naive datetime expressed in ``tz_name`` to a naive UTC datetime."""
    tz = pytz.timezone(tz_name or 'UTC')
    return tz.localize(dt, is_dst=False).astimezone(pytz.utc).replace(tzinfo=None)


def parse_naive_datetime(value, label):
    if not isinstance(value, str) or not value.strip():
        raise InvalidAttendanceRecord("%s is missing or not a string" % label)
    value = value.strip()
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise InvalidAttendanceRecord("%s has an invalid format: %r" % (label, value[:40]))
