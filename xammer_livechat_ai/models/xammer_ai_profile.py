# -*- coding: utf-8 -*-
from odoo import api, fields, models

from ..services.retrieval import FaqItem, Knowledge, ServiceItem

DEFAULT_QUESTIONS = {
    'name': "Could you tell me your full name?",
    'email': "What is your email address?",
    'phone': "What phone number can our team reach you on?",
    'company': "What is the name of your company?",
    'service': "Which service do you need?",
}
DEFAULT_ERRORS = {
    'name': "Please enter your full name (letters only).",
    'email': "That doesn't look like a valid email address. Please try again.",
    'phone': "Please enter a valid phone number, for example +1 415 555 0100.",
    'company': "Please enter your company name.",
    'service': "Please tell me which service you need.",
}


class XammerAiProfile(models.Model):
    _name = 'xammer.ai.profile'
    _description = 'Xammer AI Knowledge Profile'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=False)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, index=True)

    # Identity and knowledge
    bot_display_name = fields.Char('Assistant Name', default='Xammer Assistant', required=True)
    company_name = fields.Char('Company Name', required=True, default=lambda self: self.env.company.name)
    company_profile = fields.Text('Company Profile', help='Who the company is, what it does, where it operates.')
    business_info = fields.Text(
        'Business Information',
        help='Facts the assistant may share: opening hours, locations, processes, policies, contact channels.')
    ai_instructions = fields.Text(
        'Custom Instructions',
        help='Extra guidance for the assistant (tone, topics to avoid). It cannot override the built-in safety rules.')
    response_style = fields.Selection(
        [('concise', 'Concise (1-2 sentences)'), ('balanced', 'Balanced (up to 3 sentences)'), ('detailed', 'Detailed (up to 5 sentences)')],
        default='concise', required=True)
    max_faq_context = fields.Integer('FAQs per Answer', default=5,
                                     help='Maximum number of matching FAQs sent to the AI with each question.')
    service_ids = fields.One2many('xammer.ai.service', 'profile_id', 'Services', context={'active_test': False})
    faq_ids = fields.One2many('xammer.ai.faq', 'profile_id', 'FAQs', context={'active_test': False})
    service_count = fields.Integer(compute='_compute_counts')
    faq_count = fields.Integer(compute='_compute_counts')

    # Visitor-facing texts
    unknown_answer_text = fields.Char(
        'Unknown Question Reply', translate=True,
        default="I don't have that information right now, but our team can help.")
    fallback_text = fields.Char(
        'AI Unavailable Reply', translate=True,
        default="Sorry, I can't answer right now. Please try again in a moment or ask to talk to our team.")
    limit_text = fields.Char(
        'Message Limit Reply', translate=True,
        default="You've reached the chat limit for this conversation. Our team will follow up with you.")
    daily_limit_text = fields.Char(
        'Daily Limit Message', translate=True,
        default="You've reached today's limit for new conversations. Please try again tomorrow or contact us directly.")
    contact_done_text = fields.Char(
        'Contact Capture Done', translate=True,
        default="Thank you! Your details have been shared with our team.")
    question_name = fields.Char('Ask Name', translate=True, default=DEFAULT_QUESTIONS['name'])
    question_email = fields.Char('Ask Email', translate=True, default=DEFAULT_QUESTIONS['email'])
    question_phone = fields.Char('Ask Phone', translate=True, default=DEFAULT_QUESTIONS['phone'])
    question_company = fields.Char('Ask Company', translate=True, default=DEFAULT_QUESTIONS['company'])
    question_service = fields.Char('Ask Service', translate=True, default=DEFAULT_QUESTIONS['service'])
    error_name = fields.Char('Invalid Name', translate=True, default=DEFAULT_ERRORS['name'])
    error_email = fields.Char('Invalid Email', translate=True, default=DEFAULT_ERRORS['email'])
    error_phone = fields.Char('Invalid Phone', translate=True, default=DEFAULT_ERRORS['phone'])
    error_company = fields.Char('Invalid Company', translate=True, default=DEFAULT_ERRORS['company'])
    error_service = fields.Char('Invalid Service', translate=True, default=DEFAULT_ERRORS['service'])

    _max_faq_context_check = models.Constraint(
        'CHECK(max_faq_context >= 0 AND max_faq_context <= 20)', 'FAQs per answer must be between 0 and 20.')

    @api.depends('service_ids', 'faq_ids')
    def _compute_counts(self):
        for profile in self:
            profile.service_count = len(profile.service_ids)
            profile.faq_count = len(profile.faq_ids)

    def _active_service_names(self):
        self.ensure_one()
        return self.service_ids.filtered('active').sorted(lambda s: (s.sequence, s.id)).mapped('name')

    def _question(self, stage):
        self.ensure_one()
        return self['question_%s' % stage] or DEFAULT_QUESTIONS[stage]

    def _error(self, stage):
        self.ensure_one()
        return self['error_%s' % stage] or DEFAULT_ERRORS[stage]

    def _to_knowledge(self):
        """Snapshot used by the AI service (plain Python, no ORM)."""
        self.ensure_one()
        return Knowledge(
            company_name=self.company_name or '',
            bot_name=self.bot_display_name or 'Assistant',
            company_profile=self.company_profile or '',
            business_info=self.business_info or '',
            instructions=self.ai_instructions or '',
            response_style=self.response_style or 'concise',
            unknown_answer_text=self.unknown_answer_text or '',
            max_faq_context=self.max_faq_context,
            services=[
                ServiceItem(name=s.name, description=s.description or '')
                for s in self.service_ids.filtered('active').sorted(lambda s: (s.sequence, s.id))
            ],
            faqs=[
                FaqItem(question=f.question, answer=f.answer or '', keywords=f.keywords or '')
                for f in self.faq_ids.filtered('active').sorted(lambda f: (f.sequence, f.id))
            ],
        )

    def action_open_services(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Services'), 'res_model': 'xammer.ai.service',
            'view_mode': 'list,form', 'domain': [('profile_id', '=', self.id)],
            'context': {'default_profile_id': self.id, 'active_test': False},
        }

    def action_open_faqs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('FAQs'), 'res_model': 'xammer.ai.faq',
            'view_mode': 'list,form', 'domain': [('profile_id', '=', self.id)],
            'context': {'default_profile_id': self.id, 'active_test': False},
        }
