# -*- coding: utf-8 -*-
from odoo import fields, models

from .dummy_data import build_dummy_feed


class AttendanceDummyDataset(models.AbstractModel):
    _name = 'attendance.dummy.dataset'
    _description = "Dummy Biometric Feed"

    def _get_feed(self, date_from, date_to, include_invalid=False):
        return build_dummy_feed(
            date_from, date_to, today=fields.Date.today(), include_invalid=include_invalid)
