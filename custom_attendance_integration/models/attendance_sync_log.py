# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AttendanceSyncLog(models.Model):
    _name = 'attendance.sync.log'
    _description = "Attendance Synchronization Log"
    _order = 'start_date desc, id desc'

    name = fields.Char(compute='_compute_name', store=True)
    config_id = fields.Many2one(
        'attendance.sync.config', string="Provider", required=True,
        ondelete='cascade', index=True, readonly=True)
    company_id = fields.Many2one(related='config_id.company_id', store=True)
    trigger = fields.Selection(
        [('manual', "Manual"), ('cron', "Scheduled")], required=True, default='manual', readonly=True)
    state = fields.Selection(
        [('running', "Running"), ('success', "Success"),
         ('partial', "Partial"), ('failed', "Failed")],
        required=True, default='running', readonly=True)
    user_id = fields.Many2one('res.users', string="Triggered By", readonly=True)
    start_date = fields.Datetime(readonly=True, default=fields.Datetime.now)
    end_date = fields.Datetime(readonly=True)
    date_from = fields.Date(readonly=True)
    date_to = fields.Date(readonly=True)
    received_count = fields.Integer(readonly=True)
    created_count = fields.Integer(readonly=True)
    updated_count = fields.Integer(readonly=True)
    skipped_count = fields.Integer(readonly=True)
    failed_count = fields.Integer(readonly=True)
    message = fields.Text(readonly=True)
    line_ids = fields.One2many('attendance.sync.log.line', 'log_id', string="Rejected Records", readonly=True)

    @api.depends('config_id.name', 'start_date')
    def _compute_name(self):
        for log in self:
            log.name = "%s - %s" % (log.config_id.name or '', fields.Datetime.to_string(log.start_date) if log.start_date else '')


class AttendanceSyncLogLine(models.Model):
    _name = 'attendance.sync.log.line'
    _description = "Attendance Synchronization Log Line"
    _order = 'id'

    log_id = fields.Many2one('attendance.sync.log', required=True, ondelete='cascade', index=True, readonly=True)
    kind = fields.Selection(
        [('invalid', "Invalid Data"), ('unmapped', "Unmapped Employee"), ('error', "Processing Error")],
        required=True, readonly=True)
    external_employee_id = fields.Char(string="Biometric ID", readonly=True)
    message = fields.Text(readonly=True)
    payload = fields.Text(string="Raw Record", readonly=True)
