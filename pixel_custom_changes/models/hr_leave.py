# -*- coding: utf-8 -*-

from odoo import models, fields, _
from odoo.exceptions import UserError


class ResPartner(models.Model):
    _inherit = 'hr.leave'

    is_hr_manager = fields.Boolean(compute="_compute_is_hr_manager")

    def _compute_is_hr_manager(self):
        for leave in self:
            if self.env.user.employee_id.id == leave.employee_id.parent_id.id or self.env.user.has_group("base.group_system"):
                leave.is_hr_manager = True
            else:
                leave.is_hr_manager = False


    def _get_employee_domain(self):
        return [('id', '=', self.env.user.employee_id.id)]

    def action_approve(self, check_state=True):
        # current_employee = self.env.user.employee_id
        # leave_to_approve = self.env['hr.leave']
        # leave_to_validate = self.env['hr.leave']
        # for leave in self:
        #     # if ((check_state and leave.can_validate or not check_state and
        #     #      leave.validation_type != "both") and
        #     #         self.env.user.has_group("hr_holidays.group_hr_holidays_manager")):
        #     #     leave_to_validate += leave
        #     #     if leave.state != 'validate1' and self.employee_id.leave_manager_id.id != self.env.user.id:
        #     #         raise UserError(self.env._(
        #     #             'You cannot approve this leave, Manager need approve first.'))
        #     # elif (check_state and leave.can_approve or not check_state and
        #     #       leave.validation_type == 'both'):
        #     #     leave_to_approve += leave
        #
        #     is_leave_manager = (
        #             leave.employee_id.leave_manager_id.id == self.env.user.id
        #     )
        #     is_hr_manager = self.env.user.has_group(
        #         'hr_holidays.group_hr_holidays_manager'
        #     )
        #     # Direct validation when HR Manager is also Leave Manager
        #     if is_hr_manager and is_leave_manager:
        #         leave_to_validate += leave
        #
        #     elif ((check_state and leave.can_validate or not check_state and
        #            leave.validation_type != "both")
        #             and is_hr_manager
        #     ):
        #         leave_to_validate += leave
        #
        #         if leave.state != 'validate1' and not is_leave_manager:
        #             raise UserError(_(
        #                 'You cannot approve this leave, Manager need approve first.'))
        #
        #     elif (
        #             check_state and leave.can_approve or
        #             not check_state and leave.validation_type == 'both'
        #     ):
        #         leave_to_approve += leave
        #     else:
        #         raise UserError(self.env._('You cannot approve this leave.'))
        # leave_to_approve.write(
        #     {'state': 'validate1', 'first_approver_id': current_employee.id})
        # leave_to_validate._action_validate(check_state)

        current_user = self.env.user
        current_employee = current_user.employee_id

        leave_to_approve = self.env['hr.leave']
        leave_to_validate = self.env['hr.leave']

        # Keep standard Odoo behavior for non-two-step approvals
        standard_leaves = self.filtered(
            lambda leave: leave.validation_type != 'both'
        )

        # Custom approval workflow for two-step approvals
        custom_leaves = self - standard_leaves

        for leave in custom_leaves:

            employee = leave.employee_id

            # Both fields are res.users Many2one fields
            hr_responsible = employee.hr_responsible_id
            time_off_approver = employee.leave_manager_id

            is_hr_responsible = hr_responsible == current_user
            is_time_off_approver = time_off_approver == current_user

            # Case 1: Both approvers are the same user
            if (
                    hr_responsible
                    and hr_responsible == time_off_approver
                    and is_hr_responsible
            ):
                leave_to_validate += leave

            # Case 2: First approval by HR Responsible
            elif (
                    leave.state == 'confirm'
                    and is_hr_responsible
            ):
                leave_to_approve += leave

            # Case 3: Second approval by Time Off
            elif (
                    leave.state == 'validate1'
                    and is_time_off_approver
            ):
                leave_to_validate += leave

            else:
                raise UserError(_(
                    'You are not authorized to approve this leave '
                    'at the current approval stage.'
                ))

        # First approval: HR Responsible
        if leave_to_approve:
            leave_to_approve.write({
                'state': 'validate1',
                'first_approver_id': current_employee.id,
            })

        # Final approval: Time Off or same user
        if leave_to_validate:
            leave_to_validate._action_validate(check_state)

        # Original Odoo approval logic for other configurations
        if standard_leaves:
            super(HrLeave, standard_leaves).action_approve(check_state)


        if not self.env.context.get('leave_fast_create'):
            self.activity_update()
        return True
