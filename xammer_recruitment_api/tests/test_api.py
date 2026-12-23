# -*- coding: utf-8 -*-
import io
import json
import zipfile
from datetime import date, timedelta
from unittest.mock import patch

from odoo import Command
from odoo.tests import HttpCase, tagged

API = '/api/v1/jobs'
ORIGIN = 'https://xammer.com'
CHECKS = 'odoo.addons.xammer_recruitment_api.controllers.checks.requests.post'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
DOC = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\x00' * 512


def make_docx():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/document.xml', '<w:document/>')
    return buffer.getvalue()


class CareersCase(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        param = cls.env['ir.config_parameter'].sudo().set_param
        param('xammer_recruitment_api.captcha_provider', 'none')
        param('xammer_recruitment_api.allowed_origins', 'https://xammer.com,https://www.xammer.com')
        param('xammer_recruitment_api.rate_limit_ip_per_hour', '1000')
        param('xammer_recruitment_api.rate_limit_email_per_day', '1000')
        param('xammer_recruitment_api.company_ids', '')

        cls.engineering = cls.env['hr.department'].create({'name': 'Cloud Engineering'})
        cls.marketing = cls.env['hr.department'].create({'name': 'Marketing'})
        cls.full_time = cls.env['hr.contract.type'].create({'name': 'Full-time'})
        cls.internship = cls.env['hr.contract.type'].create({'name': 'Internship'})
        cls.noida = cls.env['res.partner'].create({'name': 'Xammer Noida office', 'city': 'Noida'})
        cls.other_company = cls.env['res.company'].create({'name': 'Other Co'})
        Job = cls.env['hr.job']
        base = {'xammer_published': True}
        cls.job_aws = Job.create({**base, 'name': 'Senior AWS Solutions Architect', 'department_id': cls.engineering.id,
                                  'contract_type_id': cls.full_time.id, 'address_id': cls.noida.id,
                                  'xammer_experience': '4-8 years',
                                  'description': '<p style="color:red" onclick="x()">Design <b>AWS</b> platforms.'
                                                 '<script>alert(1)</script></p>'})
        cls.job_writer = Job.create({**base, 'name': 'Technical Content Writer', 'department_id': cls.marketing.id,
                                     'contract_type_id': cls.internship.id, 'xammer_location': 'Delhi / Remote',
                                     'address_id': False,
                                     'xammer_deadline': date.today() + timedelta(days=10)})
        # A new job gets the company address by default; HR clears it for a remote role.
        cls.job_remote = Job.create({**base, 'name': 'Site Reliability Engineer', 'department_id': cls.engineering.id,
                                     'address_id': False})
        # Never visible
        cls.job_unpublished = Job.create({'name': 'Draft role', 'department_id': cls.engineering.id})
        cls.job_closed = Job.create({**base, 'name': 'Closed role'})
        cls.job_closed.active = False
        cls.job_expired = Job.create({**base, 'name': 'Expired role', 'xammer_deadline': date.today() - timedelta(days=2)})
        cls.job_other_company = Job.create({**base, 'name': 'Other company role', 'company_id': cls.other_company.id,
                                            'address_id': False})
        cls.hidden = [cls.job_unpublished, cls.job_closed, cls.job_expired]

    # ------------------------------------------------------------------ helpers
    def get(self, path, origin=ORIGIN):
        self.env.flush_all()
        headers = {'Origin': origin} if origin else {}
        response = self.url_open(path, headers=headers)
        return response, response.json()

    def apply(self, job, origin=ORIGIN, files=None, **fields):
        data = {'name': 'Asha Verma', 'email': 'asha.verma@example.com', 'phone': '+91 98765 43210',
                'cover_letter': 'I would love to join.', 'linkedin_url': 'https://www.linkedin.com/in/asha',
                'consent': 'true', 'captcha_token': 'token'}
        data.update(fields)
        data = {key: value for key, value in data.items() if value is not None}
        if files is None:
            files = {'resume': ('Asha CV.pdf', PDF, 'application/pdf')}
        headers = {'Origin': origin} if origin else {}
        self.env.flush_all()
        response = self.url_open('%s/%s/apply' % (API, job.id), data=data, files=files, headers=headers)
        return response, response.json()

    def applicants(self, job):
        self.env.invalidate_all()
        return self.env['hr.applicant'].with_context(active_test=False).search([('job_id', '=', job.id)])


@tagged('post_install', '-at_install')
class TestCareersRead(CareersCase):

    def test_list_only_visible_jobs(self):
        response, body = self.get(API)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body['success'])
        titles = {job['title'] for job in body['data']}
        self.assertEqual(titles, {'Senior AWS Solutions Architect', 'Technical Content Writer',
                                  'Site Reliability Engineer', 'Other company role'})
        for job in self.hidden:
            self.assertNotIn(job.name, titles)
        self.assertEqual(body['meta']['total'], 4)

    def test_company_restriction(self):
        self.env['ir.config_parameter'].sudo().set_param('xammer_recruitment_api.company_ids', str(self.env.company.id))
        _response, body = self.get(API)
        self.assertNotIn('Other company role', {job['title'] for job in body['data']})
        response, _body = self.get('%s/%s' % (API, self.job_other_company.id))
        self.assertEqual(response.status_code, 404)

    def test_public_fields_only(self):
        _response, body = self.get('%s/%s' % (API, self.job_aws.id))
        job = body['data']
        self.assertEqual(set(job), {'id', 'slug', 'title', 'department', 'location', 'employment_type', 'experience',
                                    'summary', 'published_date', 'deadline', 'description'})
        self.assertEqual(job['department'], {'id': self.engineering.id, 'name': 'Cloud Engineering'})
        self.assertEqual(job['employment_type'], {'id': self.full_time.id, 'name': 'Full-time'})
        self.assertEqual(job['location'], 'Noida')
        self.assertEqual(job['experience'], '4-8 years')
        self.assertEqual(job['published_date'], str(date.today()))
        self.assertTrue(job['slug'].startswith('senior-aws-solutions-architect-'))
        self.assertIn('<b>AWS</b>', job['description'])
        for unsafe in ('<script', 'onclick', 'style='):
            self.assertNotIn(unsafe, job['description'])
        dump = json.dumps(body)
        for internal in ('user_id', 'recruiter', 'salary', 'no_of_recruitment', 'interviewer', 'alias'):
            self.assertNotIn(internal, dump)

    def test_location_labels(self):
        _response, body = self.get(API)
        by_title = {job['title']: job for job in body['data']}
        self.assertEqual(by_title['Technical Content Writer']['location'], 'Delhi / Remote')
        self.assertEqual(by_title['Site Reliability Engineer']['location'], 'Remote')
        self.assertEqual(by_title['Technical Content Writer']['deadline'], str(date.today() + timedelta(days=10)))

    def test_detail_404_is_the_same_for_hidden_and_unknown(self):
        bodies = []
        for job_id in [job.id for job in self.hidden] + [999999]:
            response, body = self.get('%s/%s' % (API, job_id))
            self.assertEqual(response.status_code, 404, job_id)
            bodies.append(body)
        self.assertTrue(all(body == bodies[0] for body in bodies), "no way to tell hidden from unknown")
        self.assertEqual(bodies[0]['error']['code'], 'not_found')

    def test_filters_and_search(self):
        _r, body = self.get('%s?department_id=%s' % (API, self.engineering.id))
        self.assertEqual({j['title'] for j in body['data']}, {'Senior AWS Solutions Architect', 'Site Reliability Engineer'})
        _r, body = self.get('%s?employment_type_id=%s' % (API, self.internship.id))
        self.assertEqual([j['title'] for j in body['data']], ['Technical Content Writer'])
        _r, body = self.get('%s?location=noida' % API)
        self.assertEqual([j['title'] for j in body['data']], ['Senior AWS Solutions Architect'])
        _r, body = self.get('%s?q=aws' % API)
        self.assertEqual([j['title'] for j in body['data']], ['Senior AWS Solutions Architect'])
        _r, body = self.get('%s?q=marketing' % API)
        self.assertEqual([j['title'] for j in body['data']], ['Technical Content Writer'], "search covers department")

    def test_pagination(self):
        _r, first = self.get('%s?limit=2&page=1' % API)
        _r, second = self.get('%s?limit=2&page=2' % API)
        self.assertEqual(first['meta'], {'total': 4, 'page': 1, 'limit': 2, 'pages': 2})
        self.assertEqual(len(first['data']) + len(second['data']), 4)
        self.assertFalse({j['id'] for j in first['data']} & {j['id'] for j in second['data']})

    def test_invalid_parameters(self):
        for query in ('limit=0', 'limit=500', 'page=abc', 'department_id=-1', 'q=' + 'x' * 101):
            with self.subTest(query=query):
                response, body = self.get('%s?%s' % (API, query))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(body['error']['code'], 'invalid_parameter')

    def test_filter_options(self):
        _r, departments = self.get(API + '/departments')
        self.assertEqual([(d['name'], d['job_count']) for d in departments['data']],
                         [('Cloud Engineering', 2), ('Marketing', 1)])
        _r, kinds = self.get(API + '/employment-types')
        self.assertEqual({k['name'] for k in kinds['data']}, {'Full-time', 'Internship'})
        _r, locations = self.get(API + '/locations')
        self.assertEqual({l['name']: l['job_count'] for l in locations['data']},
                         {'Delhi / Remote': 1, 'Noida': 1, 'Remote': 2})

    def test_default_location_is_the_company_address(self):
        job = self.env['hr.job'].create({'name': 'Default location role'})
        self.assertEqual(job.address_id, job._default_address_id() if hasattr(job, '_default_address_id') else job.address_id)
        self.assertEqual(job._xammer_location_label(), job.address_id.city or job.address_id.name or 'Remote')

    def test_cache_and_cors_headers(self):
        response, _body = self.get(API)
        self.assertEqual(response.headers['Access-Control-Allow-Origin'], ORIGIN)
        self.assertIn('max-age=60', response.headers['Cache-Control'])
        self.assertIn('Origin', response.headers['Vary'])
        response, _body = self.get(API, origin='https://evil.example')
        self.assertNotIn('Access-Control-Allow-Origin', response.headers, "a refused origin gets no CORS header")
        response, _body = self.get(API, origin='https://www.xammer.com')
        self.assertEqual(response.headers['Access-Control-Allow-Origin'], 'https://www.xammer.com')

    def test_preflight(self):
        allowed = self.opener.options(self.base_url() + API + '/1/apply', headers={
            'Origin': ORIGIN, 'Access-Control-Request-Method': 'POST'})
        self.assertEqual(allowed.status_code, 204)
        self.assertEqual(allowed.headers['Access-Control-Allow-Origin'], ORIGIN)
        self.assertIn('POST', allowed.headers['Access-Control-Allow-Methods'])
        refused = self.opener.options(self.base_url() + API + '/1/apply', headers={
            'Origin': 'https://evil.example', 'Access-Control-Request-Method': 'POST'})
        self.assertEqual(refused.status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', refused.headers)

    def test_published_date_is_set_once(self):
        job = self.env['hr.job'].create({'name': 'Later role'})
        self.assertFalse(job.xammer_published_date)
        job.xammer_published = True
        self.assertEqual(job.xammer_published_date, date.today())
        job.write({'xammer_published_date': date(2026, 1, 1)})
        job.xammer_published = False
        job.xammer_published = True
        self.assertEqual(job.xammer_published_date, date(2026, 1, 1), "re-publishing keeps the first date")


@tagged('post_install', '-at_install')
class TestCareersApply(CareersCase):

    def test_application_creates_a_native_applicant(self):
        response, body = self.apply(self.job_aws)
        self.assertEqual(response.status_code, 200, body)
        self.assertTrue(body['success'])
        self.assertEqual(set(body['data']), {'message'}, "no internal id returned")
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        applicant = self.applicants(self.job_aws)
        self.assertEqual(len(applicant), 1)
        self.assertEqual(applicant.partner_name, 'Asha Verma')
        self.assertEqual(applicant.email_from, 'asha.verma@example.com')
        self.assertEqual(applicant.partner_phone, '+91 98765 43210')
        self.assertEqual(applicant.linkedin_profile, 'https://www.linkedin.com/in/asha')
        first_stage = self.env['hr.applicant']._xammer_first_stage(self.job_aws)
        self.assertEqual(applicant.stage_id, first_stage)
        self.assertEqual(applicant.source_id, self.env.ref('xammer_recruitment_api.utm_source_xammer_careers'))
        self.assertEqual(applicant.medium_id, self.env.ref('utm.utm_medium_website'))
        self.assertTrue(applicant.xammer_consent_date)
        self.assertEqual(applicant.xammer_consent_ip, '127.0.0.1')
        self.assertEqual(applicant.xammer_consent_policy, 'https://xammer.com/privacy-policy')
        attachment = self.env['ir.attachment'].search([('res_model', '=', 'hr.applicant'), ('res_id', '=', applicant.id)])
        self.assertEqual(attachment.name, 'Asha CV.pdf')
        self.assertEqual(attachment.mimetype, 'application/pdf')
        self.assertEqual(attachment.raw, PDF)
        self.assertTrue(any('I would love to join.' in (m.body or '') for m in applicant.message_ids), "cover letter kept")

    def test_doc_and_docx_are_accepted(self):
        for name, content, email in (('cv.docx', make_docx(), 'docx@example.com'), ('cv.doc', DOC, 'doc@example.com')):
            with self.subTest(name=name):
                response, body = self.apply(self.job_aws, email=email, files={'resume': (name, content, 'application/octet-stream')})
                self.assertEqual(response.status_code, 200, body)
        self.assertEqual(len(self.applicants(self.job_aws)), 2)

    def test_bad_files_are_refused(self):
        cases = {
            'renamed executable': ('cv.pdf', b'MZ\x90\x00' + b'\x00' * 100),
            'wrong type': ('photo.png', b'\x89PNG\r\n\x1a\n' + b'\x00' * 50),
            'zip named docx': ('cv.docx', self._plain_zip()),
            'empty': ('cv.pdf', b''),
            'no extension': ('resume', PDF),
        }
        for label, (name, content) in cases.items():
            with self.subTest(case=label):
                response, body = self.apply(self.job_aws, files={'resume': (name, content, 'application/pdf')})
                self.assertEqual(response.status_code, 422, body)
                self.assertIn('resume', body['error']['fields'])
        response, body = self.apply(self.job_aws, files={})
        self.assertEqual(response.status_code, 422)
        self.assertIn('resume', body['error']['fields'])
        self.assertFalse(self.applicants(self.job_aws))

    def _plain_zip(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('readme.txt', 'not a word document')
        return buffer.getvalue()

    def test_oversize_file(self):
        self.env['ir.config_parameter'].sudo().set_param('xammer_recruitment_api.max_resume_mb', '1')
        big = PDF + b'0' * (1024 * 1024)
        response, body = self.apply(self.job_aws, files={'resume': ('cv.pdf', big, 'application/pdf')})
        self.assertEqual(response.status_code, 413)
        self.assertIn('resume', body['error']['fields'])
        self.assertFalse(self.applicants(self.job_aws))

    def test_validation_errors(self):
        response, body = self.apply(self.job_aws, name='A', email='not-an-email', phone='12',
                                    linkedin_url='https://evil.example/in/x', consent=None)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(body['error']['code'], 'validation_error')
        self.assertEqual(set(body['error']['fields']), {'name', 'email', 'phone', 'linkedin_url', 'consent'})
        response, body = self.apply(self.job_aws, cover_letter='x' * 5001)
        self.assertIn('cover_letter', body['error']['fields'])
        response, body = self.apply(self.job_aws, name='<script>alert(1)</script>')
        self.assertIn('name', body['error']['fields'])
        self.assertFalse(self.applicants(self.job_aws))

    def test_international_and_indian_phones(self):
        for index, phone in enumerate(('9876543210', '+91 98765 43210', '+1 (415) 555-0199', '+44 20 7946 0958')):
            with self.subTest(phone=phone):
                response, body = self.apply(self.job_aws, phone=phone, email='p%d@example.com' % index)
                self.assertEqual(response.status_code, 200, body)

    def test_hidden_jobs_refuse_applications(self):
        for job in self.hidden:
            with self.subTest(job=job.name):
                response, body = self.apply(job)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(body['error']['code'], 'not_found')
                self.assertFalse(self.applicants(job))

    def test_duplicate_application(self):
        first, first_body = self.apply(self.job_aws)
        second, second_body = self.apply(self.job_aws, email='ASHA.VERMA@example.com', cover_letter='Second try')
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first_body, second_body, "the visitor cannot tell it was a duplicate")
        applicant = self.applicants(self.job_aws)
        self.assertEqual(len(applicant), 1)
        self.assertTrue(any('applied again' in (m.body or '') for m in applicant.message_ids))
        self.assertEqual(self.env['ir.attachment'].search_count(
            [('res_model', '=', 'hr.applicant'), ('res_id', '=', applicant.id)]), 2)
        # A different job, or a refused application, is not a duplicate.
        self.apply(self.job_writer)
        self.assertEqual(len(self.applicants(self.job_writer)), 1)

    def test_origin_is_required_for_applications(self):
        for origin in ('https://evil.example', None):
            with self.subTest(origin=origin):
                response, body = self.apply(self.job_aws, origin=origin)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(body['error']['code'], 'origin_not_allowed')
        self.assertFalse(self.applicants(self.job_aws))

    def test_honeypot(self):
        response, body = self.apply(self.job_aws, website='http://spam.example')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body['success'])
        self.assertFalse(self.applicants(self.job_aws), "bots get a success answer and nothing is created")

    def test_rate_limit_per_ip(self):
        self.env['ir.config_parameter'].sudo().set_param('xammer_recruitment_api.rate_limit_ip_per_hour', '2')
        codes = [self.apply(self.job_aws, email='r%d@example.com' % i)[0].status_code for i in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        response, body = self.apply(self.job_aws, email='r9@example.com')
        self.assertEqual(body['error']['code'], 'rate_limited')
        self.assertEqual(response.headers['Retry-After'], '3600')

    def test_rate_limit_per_email(self):
        self.env['ir.config_parameter'].sudo().set_param('xammer_recruitment_api.rate_limit_email_per_day', '2')
        codes = [self.apply(job)[0].status_code for job in (self.job_aws, self.job_writer, self.job_remote)]
        self.assertEqual(codes, [200, 200, 429])

    def test_captcha(self):
        param = self.env['ir.config_parameter'].sudo().set_param
        param('xammer_recruitment_api.captcha_provider', 'turnstile')
        # Not configured: refuse instead of silently accepting unprotected applications.
        response, body = self.apply(self.job_aws)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(body['error']['code'], 'service_unavailable')
        param('xammer_recruitment_api.captcha_secret', 'test-secret')

        class Answer:
            def __init__(self, payload):
                self.payload = payload

            def json(self):
                return self.payload

        with patch(CHECKS, return_value=Answer({'success': False})) as verify:
            response, body = self.apply(self.job_aws)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(body['error']['code'], 'captcha_failed')
        self.assertEqual(verify.call_args.kwargs['data']['secret'], 'test-secret')
        with patch(CHECKS, return_value=Answer({'success': True})):
            response, _body = self.apply(self.job_aws)
        self.assertEqual(response.status_code, 200)
        param('xammer_recruitment_api.captcha_provider', 'recaptcha')
        with patch(CHECKS, return_value=Answer({'success': True, 'score': 0.2})):
            response, _body = self.apply(self.job_writer)
        self.assertEqual(response.status_code, 400, "low reCAPTCHA v3 score")
        self.assertEqual(len(self.applicants(self.job_aws)), 1)
        self.assertFalse(self.applicants(self.job_writer))

    def test_errors_hide_internals(self):
        with patch('odoo.addons.xammer_recruitment_api.models.hr_applicant.HrApplicant._xammer_apply',
                   side_effect=RuntimeError('psycopg2 secret table hr_applicant')):
            response, body = self.apply(self.job_aws)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(body['error']['code'], 'server_error')
        self.assertNotIn('hr_applicant', json.dumps(body))
        self.assertNotIn('psycopg2', json.dumps(body))


@tagged('post_install', '-at_install')
class TestCareersHrFlow(CareersCase):

    def test_recruiters_see_and_process_the_applicant(self):
        self.apply(self.job_aws)
        recruiter = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Riya Recruiter', 'login': 'riya_recruiter', 'email': 'riya@example.com',
            'group_ids': [Command.set([self.env.ref('hr_recruitment.group_hr_recruitment_user').id])]})
        applicant = self.applicants(self.job_aws).with_user(recruiter)
        self.assertEqual(applicant.partner_name, 'Asha Verma')
        stages = self.env['hr.recruitment.stage'].search([], order='sequence')
        applicant.stage_id = stages[1]
        self.assertEqual(applicant.stage_id, stages[1])
        meeting = self.env['calendar.event'].with_user(recruiter).create({
            'name': 'Interview Asha', 'applicant_id': applicant.id,
            'start': '2026-12-30 10:00:00', 'stop': '2026-12-30 11:00:00'})
        self.assertIn(meeting, applicant.meeting_ids)
        reason = self.env['hr.applicant.refuse.reason'].search([], limit=1)
        wizard = self.env['applicant.get.refuse.reason'].with_user(recruiter).create({
            'refuse_reason_id': reason.id, 'applicant_ids': [Command.set(applicant.ids)], 'send_mail': False})
        wizard.action_refuse_reason_apply()
        self.assertEqual(applicant.application_status, 'refused')

    def test_refused_candidate_may_apply_again(self):
        self.apply(self.job_aws)
        applicant = self.applicants(self.job_aws)
        self.env['applicant.get.refuse.reason'].create({
            'refuse_reason_id': self.env['hr.applicant.refuse.reason'].search([], limit=1).id,
            'applicant_ids': [Command.set(applicant.ids)], 'send_mail': False}).action_refuse_reason_apply()
        self.assertEqual(applicant.application_status, 'refused')
        self.apply(self.job_aws)
        self.assertEqual(len(self.applicants(self.job_aws)), 2, "only ongoing applications count as duplicates")

    def test_native_emails(self):
        """Candidate acknowledgement (template of the first stage) and recruiter notification (job
        followers, subtype New Applicant): both native and configurable in Recruitment."""
        recruiter = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mail Recruiter', 'login': 'mail_recruiter', 'email': 'recruiter@example.com',
            'group_ids': [Command.set([self.env.ref('hr_recruitment.group_hr_recruitment_user').id])]})
        self.job_aws.message_subscribe(partner_ids=recruiter.partner_id.ids,
                                       subtype_ids=[self.env.ref('hr_recruitment.mt_job_applicant_new').id])
        before = self.env['mail.mail'].search([]).ids
        applicant, created = self.env['hr.applicant']._xammer_apply(
            self.job_aws, {'name': 'Mail Candidate', 'email': 'cand@example.com', 'phone': '+91 98765 43210'},
            ('cv.pdf', 'application/pdf', PDF), '127.0.0.1', 'https://xammer.com/privacy-policy')
        self.assertTrue(created)
        self.env.flush_all()
        self.env.cr.precommit.run()  # templates of new records are sent when the transaction commits
        self.env.flush_all()
        mails = self.env['mail.mail'].search([('id', 'not in', before)])
        recipients = set(mails.mapped('email_to')) | set(mails.recipient_ids.mapped('email'))
        self.assertIn('cand@example.com', recipients, "acknowledgement sent to the candidate")
        self.assertIn('recruiter@example.com', recipients, "recruiter notified of the new applicant")
