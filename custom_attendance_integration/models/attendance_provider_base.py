# -*- coding: utf-8 -*-
from odoo import models


class AttendanceProviderBase(models.AbstractModel):
    """Contract every data provider must fulfil.

    A provider only knows how to *fetch* raw rows. It does not validate,
    map employees or touch hr.attendance; that is the synchronization
    service's job. To add a real provider (e.g. the AWS biometric database):

    1. ``provider_type`` selection_add on attendance.sync.config
    2. a model ``attendance.provider.<type>`` inheriting this one
    3. implement ``_fetch_records`` returning the row format below
    """
    _name = 'attendance.provider.base'
    _description = "Attendance Provider Interface"

    def _fetch_batch(self, config, date_from, date_to):
        """Return ``(rows, watermark, ignored)``.

        ``watermark`` is the highest source record id read (None for providers that are
        not incremental) and ``ignored`` counts source rows that are not attendance
        (e.g. weekly off). The default wraps ``_fetch_records`` so existing providers
        keep working unchanged.
        """
        return self._fetch_records(config, date_from, date_to), None, 0

    def _fetch_records(self, config, date_from, date_to):
        """Return a list of dicts (date_from/date_to are inclusive ``date`` objects)::

            {
                'external_employee_id': 'BIO001',
                'employee_name': 'Rahul Sharma',          # informational
                'attendance_date': '2026-11-28',          # informational
                'check_in': '2026-11-28 09:15:00',        # naive, in config.timezone
                'check_out': '2026-11-28 18:10:00',       # or None/'' when still open
                'source': 'biometric',                    # biometric | api
            }

        Raise ``odoo.exceptions.UserError`` with a readable message on failure.
        """
        raise NotImplementedError("Providers must implement _fetch_records().")
