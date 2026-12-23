# -*- coding: utf-8 -*-
{
    'name': 'Xammer Careers API',
    'summary': 'Public JSON API for the xammer.com careers page (React), backed by Odoo Recruitment',
    'description': """
Lets the separately hosted React website show the jobs HR publishes in Odoo Recruitment and send
applications straight into Recruitment.

* HR: "Show on Xammer.com" switch, experience, application deadline and website location on the
  native job form. Everything else (stages, recruiters, interviews, refusals, hiring) is native.
* Public API under /api/v1/jobs: list, detail, departments, locations, employment types, apply.
* Applications become native applicants on the job, in its first stage, with the resume attached,
  the source "Xammer.com Careers" and the privacy consent recorded.
* Security: CORS limited to configured origins, captcha (Cloudflare Turnstile or Google reCAPTCHA)
  verified on the server, honeypot, rate limits per IP and per email, strict file checks, no
  internal fields or error details exposed.
""",
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Recruitment',
    'author': 'Xammer',
    'website': 'https://xammer.com',
    'license': 'LGPL-3',
    'depends': ['hr_recruitment', 'utm'],
    'external_dependencies': {'python': ['requests']},
    'data': [
        'security/ir.model.access.csv',
        'data/config_data.xml',
        'views/hr_job_views.xml',
        'views/hr_applicant_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
