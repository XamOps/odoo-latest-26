# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.addons.l10n_in_hr_payroll.models.hr_version import HrVersion as L10nInHrVersion

LTA_FIXED_AMOUNT = 4000.0
PF_EMPLOYEE_PERCENT = 0.12
PF_EMPLOYER_PERCENT = 0.13


def _pixel_get_pf_employer_selection(self):
    options = L10nInHrVersion._l10n_in_get_pf_selection(self)
    return [
        (key, self.env._("%(percentage)s%% of actual PF wages", percentage=PF_EMPLOYER_PERCENT * 100)
         if key == 'calculate' else label)
        for key, label in options
    ]


class HrVersion(models.Model):
    _inherit = 'hr.version'

    pixel_pf_wage = fields.Monetary(
        string="PF Wage", currency_field='currency_id',
        groups="hr_payroll.group_hr_payroll_user",
        help="Fixed wage used to compute the PF contributions. It is loaded from the "
             "selected Contract Template and does not change when the Wage changes.")
    pixel_pf_employee_percent = fields.Float(
        string="Employee PF Percentage (of PF wage)", default=PF_EMPLOYEE_PERCENT,
        groups="hr_payroll.group_hr_payroll_user",
        help="Employee PF contribution as a percentage of the fixed PF wage.")
    pixel_pf_employer_percent = fields.Float(
        string="Employer PF Percentage (of PF wage)", default=PF_EMPLOYER_PERCENT,
        groups="hr_payroll.group_hr_payroll_user",
        help="Employer PF contribution as a percentage of the fixed PF wage.")
    l10n_in_pf_employee_type = fields.Selection(default='calculate')
    l10n_in_pf_employer_type = fields.Selection(
        selection=_pixel_get_pf_employer_selection, default='calculate')

    _check_pixel_pf_employee_percent = models.Constraint(
        'CHECK(pixel_pf_employee_percent >= 0 and pixel_pf_employee_percent <= 1)',
        'Employee PF Percentage should be between 0% and 100%!'
    )
    _check_pixel_pf_employer_percent = models.Constraint(
        'CHECK(pixel_pf_employer_percent >= 0 and pixel_pf_employer_percent <= 1)',
        'Employer PF Percentage should be between 0% and 100%!'
    )


    @api.depends('wage', 'hourly_wage', 'wage_type', 'resource_calendar_id.hours_per_week')
    def _compute_l10n_in_leave_travel_allowance(self):
        for version in self:
            if version.company_id.country_code == 'IN' and version._l10n_in_get_montly_wage():
                version.l10n_in_leave_travel_allowance = LTA_FIXED_AMOUNT
            else:
                version.l10n_in_leave_travel_allowance = 0.0


    @api.depends('wage', 'hourly_wage', 'wage_type', 'resource_calendar_id.hours_per_week',
                 'l10n_in_basic_salary_amount', 'l10n_in_hra',
                 'l10n_in_leave_travel_allowance')
    def _compute_l10n_in_standard_allowance(self):
        for version in self:
            if version.company_id.country_code != 'IN':
                version.l10n_in_standard_allowance = 0.0
                continue
            deductions = (version.l10n_in_basic_salary_amount
                          + version.l10n_in_hra
                          + version.l10n_in_leave_travel_allowance)
            version.l10n_in_standard_allowance = max(
                version._l10n_in_get_montly_wage() - deductions, 0.0)


    def _pixel_get_pf_amount(self, pf_type, percent):
        self.ensure_one()
        pf_wage = self.pixel_pf_wage
        if self.company_id.country_code != 'IN' or not pf_wage or pf_type not in ('fixed', 'calculate'):
            return 0.0
        if pf_type == 'fixed':
            pf_cap = self.env['hr.rule.parameter']._get_parameter_from_code(
                'l10n_in_pf_amount', raise_if_not_found=False)
            if pf_cap:
                pf_wage = min(pf_wage, pf_cap)
        return pf_wage * percent

    @api.depends('pixel_pf_wage', 'l10n_in_pf_employee_type', 'pixel_pf_employee_percent')
    def _compute_l10n_in_pf_employee_amount(self):
        for version in self:
            version.l10n_in_pf_employee_amount = version._pixel_get_pf_amount(
                version.l10n_in_pf_employee_type, version.pixel_pf_employee_percent)

    @api.depends('pixel_pf_wage', 'l10n_in_pf_employer_type', 'pixel_pf_employer_percent')
    def _compute_l10n_in_pf_employer_amount(self):
        for version in self:
            version.l10n_in_pf_employer_amount = version._pixel_get_pf_amount(
                version.l10n_in_pf_employer_type, version.pixel_pf_employer_percent)

    # Load PF wage / percentages / amounts from the selected Contract Template
    @api.model
    def _get_whitelist_fields_from_template(self):
        whitelisted_fields = list(super()._get_whitelist_fields_from_template() or [])
        if self.env.company.country_id.code == "IN":
            for fname in ("pixel_pf_wage", "pixel_pf_employee_percent", "pixel_pf_employer_percent",
                          "l10n_in_pf_employee_amount", "l10n_in_pf_employer_amount"):
                if fname not in whitelisted_fields:
                    whitelisted_fields.append(fname)
        return whitelisted_fields
