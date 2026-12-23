# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import api, fields, models
from odoo.tools import email_normalize, plaintext2html

SOURCE_XMLID = 'xammer_recruitment_api.utm_source_xammer_careers'


class HrApplicant(models.Model):
    _inherit = 'hr.applicant'

    xammer_consent_date = fields.Datetime(string='Privacy Consent Date', readonly=True, copy=False)
    xammer_consent_ip = fields.Char(string='Privacy Consent IP', readonly=True, copy=False)
    xammer_consent_policy = fields.Char(string='Privacy Policy Accepted', readonly=True, copy=False)

    @api.model
    def _xammer_first_stage(self, job):
        """Same rule as Odoo's own website application form."""
        return self.env['hr.recruitment.stage'].sudo().search([
            ('fold', '=', False),
            '|', ('job_ids', '=', False), ('job_ids', '=', job.id),
        ], order='sequence asc', limit=1)

    @api.model
    def _xammer_apply(self, job, values, resume, client_ip, policy_url):
        """Create (or, for a duplicate, update) the applicant of a website application.

        ``job`` is a visible job (checked by the caller), ``values`` validated input, ``resume`` a
        validated ``(filename, mimetype, content)``. Runs as superuser: the public visitor never gets
        any right on Recruitment records. Returns ``(applicant, created)``.
        """
        Applicant = self.sudo().with_context(mail_create_nosubscribe=True)
        existing = Applicant.search([
            ('job_id', '=', job.id),
            ('email_normalized', '=', email_normalize(values['email'])),
            ('application_status', 'in', ['ongoing']),
        ], order='id desc', limit=1)
        now = fields.Datetime.now()
        if existing:
            existing._xammer_attach_resume(resume)
            existing.message_post(
                body=Markup('<p>%s</p>') % self.env._(
                    "The candidate applied again for this job on xammer.com (no new application was created).")
                + existing._xammer_cover_letter_html(values.get('cover_letter')),
                message_type='comment', subtype_xmlid='mail.mt_note')
            return existing, False

        source = self.env.ref(SOURCE_XMLID, raise_if_not_found=False)
        medium = self.env.ref('utm.utm_medium_website', raise_if_not_found=False)
        stage = self._xammer_first_stage(job)
        applicant = Applicant.create({
            'partner_name': values['name'],
            'email_from': values['email'],
            'partner_phone': values['phone'],
            'linkedin_profile': values.get('linkedin_url') or False,
            'job_id': job.id,
            'stage_id': stage.id or False,
            'source_id': source.id if source else False,
            'medium_id': medium.id if medium else False,
            'xammer_consent_date': now,
            'xammer_consent_ip': client_ip,
            'xammer_consent_policy': policy_url,
        })
        applicant._xammer_attach_resume(resume)
        if values.get('cover_letter'):
            applicant.message_post(
                body=Markup('<p><strong>%s</strong></p>') % self.env._("Cover letter")
                + applicant._xammer_cover_letter_html(values['cover_letter'], title=False),
                message_type='comment', subtype_xmlid='mail.mt_note')
        return applicant, True

    def _xammer_attach_resume(self, resume):
        self.ensure_one()
        filename, mimetype, content = resume
        return self.env['ir.attachment'].sudo().create({
            'name': filename,
            'raw': content,
            'mimetype': mimetype,
            'res_model': self._name,
            'res_id': self.id,
        })

    def _xammer_cover_letter_html(self, text, title=True):
        if not text:
            return Markup()
        body = plaintext2html(text)
        if title:
            body = Markup('<p><strong>%s</strong></p>') % self.env._("Cover letter") + body
        return body
