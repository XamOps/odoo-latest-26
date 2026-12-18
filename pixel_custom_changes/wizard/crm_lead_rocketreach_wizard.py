# -*- coding: utf-8 -*-
import logging

from markupsafe import Markup, escape

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError

from ..models.rocketreach_service import RocketReachNotFound

_logger = logging.getLogger(__name__)

# crm.lead field -> label shown in the review screen
REVIEW_FIELDS = [
    ('contact_name', 'Contact Name'),
    ('function', 'Job Position'),
    ('partner_name', 'Company Name'),
    ('website', 'Company Website'),
    ('email_from', 'Professional Email'),
    ('phone', 'Phone'),
    ('linkedin_url', 'LinkedIn Profile'),
    ('city', 'City'),
    ('state_id', 'State'),
    ('country_id', 'Country'),
    ('description', 'Notes (profile summary, appended)'),
]


class CrmLeadRocketReachWizard(models.TransientModel):
    _name = 'crm.lead.rocketreach.wizard'
    _description = 'RocketReach Fetch Wizard'

    lead_id = fields.Many2one('crm.lead', required=True, readonly=True, ondelete='cascade')
    state = fields.Selection([('select', 'Select Person'), ('review', 'Review')], default='select', readonly=True)
    note = fields.Char(readonly=True)
    candidate_ids = fields.One2many('crm.lead.rocketreach.candidate', 'wizard_id')
    line_ids = fields.One2many('crm.lead.rocketreach.line', 'wizard_id')

    # ------------------------------------------------------------------
    # Step 1: find the person
    # ------------------------------------------------------------------
    def _get_inputs(self):
        lead = self.lead_id
        return {
            'linkedin_url': (lead.linkedin_url or '').strip(),
            'email': tools.email_normalize(lead.email_from) or '',
            'name': (lead.contact_name or '').strip(),
            'employer': (lead.partner_name or '').strip(),
            'title': (lead.function or '').strip(),
            'location': (lead.city or '').strip(),
        }

    def action_start(self):
        """Look the person up from the lead data and return the next wizard step."""
        self.ensure_one()
        service = self.env['rocketreach.service']
        service._check_configured()
        data = self._get_inputs()
        # A company name alone is enough to list people working there; a name needs
        # something to narrow it down (company, job position or city).
        can_search = bool(data['employer'] or (data['name'] and (data['title'] or data['location'])))
        if not (data['linkedin_url'] or data['email'] or can_search):
            raise UserError(_(
                "Not enough information to search RocketReach. Fill in the LinkedIn profile, "
                "the business email, the company name, or the contact name together with the "
                "job position or city."))

        # Unambiguous identifiers first. A miss falls through to the next option.
        for key in ('linkedin_url', 'email'):
            if data[key]:
                try:
                    return self._show_profile(service.lookup_person(**{key: data[key]}))
                except RocketReachNotFound:
                    continue
        if not can_search:
            raise RocketReachNotFound(_("No matching person was found on RocketReach."))

        search = {
            'name': data['name'],
            'employer': data['employer'],
            'title': data['title'],
            # The city only narrows the search when there is no company to anchor it.
            'location': '' if data['employer'] else data['location'],
        }
        candidates = service.search_people(**search)
        if not candidates:
            raise RocketReachNotFound(_("No matching person was found on RocketReach."))
        # Without a contact name the match is a guess: always let the user choose.
        if len(candidates) == 1 and data['name']:
            return self._show_profile(service.lookup_person(rr_id=candidates[0]['rr_id']))

        self.candidate_ids = [fields.Command.clear()] + [fields.Command.create({
            'rr_id': c['rr_id'], 'name': c['name'], 'title': c['title'],
            'employer': c['employer'], 'location': c['location'], 'linkedin_url': c['linkedin_url'],
        }) for c in candidates]
        self.state = 'select'
        return self._reopen()

    # ------------------------------------------------------------------
    # Step 2: review
    # ------------------------------------------------------------------
    def _show_profile(self, profile):
        self.ensure_one()
        self.line_ids = [fields.Command.clear()] + [
            fields.Command.create(vals) for vals in self._build_line_vals(profile)]
        self.candidate_ids = [fields.Command.clear()]
        self.state = 'review'
        self.note = '' if profile.get('complete') else _(
            "RocketReach has not finished the lookup. Some contact details may be missing; try again later.")
        if not self.line_ids:
            raise RocketReachNotFound(_("RocketReach found the person but returned no usable information."))
        return self._reopen()

    def _build_line_vals(self, profile):
        lead = self.lead_id
        country = state = self.env['res.country']
        state = self.env['res.country.state']
        if profile.get('country_code'):
            country = self.env['res.country'].search([('code', '=ilike', profile['country_code'])], limit=1)
        if country and profile.get('region'):
            state = self.env['res.country.state'].search(
                [('country_id', '=', country.id), ('code', '=ilike', profile['region'])], limit=1)

        fetched = {
            'contact_name': profile.get('name'),
            'function': profile.get('title'),
            'partner_name': profile.get('employer'),
            'website': profile.get('website'),
            'email_from': profile.get('email'),
            'phone': profile.get('phone'),
            'linkedin_url': profile.get('linkedin_url'),
            'city': profile.get('city'),
            'state_id': state,
            'country_id': country,
            'description': self._profile_summary(profile),
        }
        vals_list = []
        for sequence, (fname, label) in enumerate(REVIEW_FIELDS):
            value = fetched.get(fname)
            if not value:
                continue
            field = lead._fields[fname]
            current = lead[fname]
            if field.type == 'many2one':
                raw, new_display = str(value.id), value.display_name
                current_display = current.display_name or ''
                same = current == value
            elif field.type == 'html':
                raw = str(value)
                new_display = tools.html2plaintext(raw).strip()
                current_display = tools.html2plaintext(current or '').strip()
                same = bool(current_display) and new_display in current_display
            else:
                raw, new_display = value, value
                current_display = current or ''
                same = self._normalize(current_display) == self._normalize(raw)
            if same:
                status = 'same'
            elif current_display:
                status = 'different'
            else:
                status = 'new'
            vals_list.append({
                'sequence': sequence,
                'field_name': fname,
                'label': _(label),
                'current_value': current_display,
                'new_value': new_display,
                'raw_value': raw,
                'status': status,
                'apply': status == 'new',
            })
        return vals_list

    @staticmethod
    def _normalize(value):
        return (value or '').strip().rstrip('/').casefold()

    @api.model
    def _profile_summary(self, profile):
        parts = []
        if profile.get('title') or profile.get('employer'):
            parts.append(' @ '.join(p for p in (profile.get('title'), profile.get('employer')) if p))
        if profile.get('location'):
            parts.append(_("Location: %s", profile['location']))
        if profile.get('industry'):
            parts.append(_("Industry: %s", profile['industry']))
        if profile.get('skills'):
            parts.append(_("Skills: %s", ', '.join(profile['skills'])))
        if not parts:
            return Markup('')
        return Markup('<p><b>%s</b><br/>%s</p>') % (
            _("RocketReach profile"), Markup('<br/>').join(escape(p) for p in parts))

    # ------------------------------------------------------------------
    # Step 3: apply
    # ------------------------------------------------------------------
    def action_update_lead(self):
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_salesman'):
            raise AccessError(_("You are not allowed to update leads from RocketReach."))
        lead = self.lead_id
        lead.check_access('write')

        vals = {}
        skipped = []
        for line in self.line_ids.filtered(lambda l: l.apply and l.status != 'same'):
            fname = line.field_name
            current = lead[fname]
            # Never fill over data that was entered after the comparison was built.
            if line.status == 'new' and current:
                skipped.append(line.label)
                continue
            vals[fname] = line._get_write_value(lead)
        if not vals:
            return self._notify(
                _("RocketReach"), _("No field was selected, the lead was not changed."), 'warning')
        lead.write(vals)
        message = _("Lead updated with %s field(s) from RocketReach.", len(vals))
        if skipped:
            message += ' ' + _("Skipped (already filled in): %s.", ', '.join(skipped))
        return self._notify(_("RocketReach"), message, 'success', close=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _("RocketReach"),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    @api.model
    def _notify(self, title, message, notif_type, close=False):
        params = {'title': title, 'message': message, 'type': notif_type, 'sticky': False}
        if close:
            params['next'] = {'type': 'ir.actions.act_window_close'}
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': params}


class CrmLeadRocketReachCandidate(models.TransientModel):
    _name = 'crm.lead.rocketreach.candidate'
    _description = 'RocketReach Candidate'

    wizard_id = fields.Many2one('crm.lead.rocketreach.wizard', required=True, ondelete='cascade')
    rr_id = fields.Integer(string="RocketReach ID", readonly=True)
    name = fields.Char(readonly=True)
    title = fields.Char(string="Job Title", readonly=True)
    employer = fields.Char(string="Company", readonly=True)
    location = fields.Char(readonly=True)
    linkedin_url = fields.Char(string="LinkedIn", readonly=True)

    def action_select(self):
        """Look up the chosen person (uses one lookup credit) and show the review."""
        self.ensure_one()
        profile = self.env['rocketreach.service'].lookup_person(rr_id=self.rr_id)
        return self.wizard_id._show_profile(profile)


class CrmLeadRocketReachLine(models.TransientModel):
    _name = 'crm.lead.rocketreach.line'
    _description = 'RocketReach Review Line'
    _order = 'sequence, id'

    wizard_id = fields.Many2one('crm.lead.rocketreach.wizard', required=True, ondelete='cascade')
    sequence = fields.Integer()
    field_name = fields.Char(readonly=True)
    label = fields.Char(readonly=True)
    current_value = fields.Char(string="Current (CRM)", readonly=True)
    new_value = fields.Char(string="Fetched (RocketReach)", readonly=True)
    raw_value = fields.Char(readonly=True)
    status = fields.Selection([
        ('new', "New information"),
        ('different', "Differs from CRM"),
        ('same', "Already identical"),
    ], readonly=True)
    apply = fields.Boolean(string="Update")

    def _get_write_value(self, lead):
        """Value to write on the lead for this line."""
        self.ensure_one()
        field = lead._fields[self.field_name]
        if field.type == 'many2one':
            return int(self.raw_value)
        if field.type == 'html':
            # Notes are appended, never replaced.
            return (lead.description or Markup('')) + Markup(self.raw_value)
        return self.raw_value
