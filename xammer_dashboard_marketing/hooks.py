# -*- coding: utf-8 -*-
"""One-time setup, shared by the install hook and the 19.0.1.1.0 upgrade.

Only configuration is touched: the Marketing flag of the two mediums that the website form and the
chatbot already set on their leads, and the Marketing dashboard sections. No lead is changed.
"""
DEFAULT_MARKETING_MEDIUMS = (
    'utm.utm_medium_website',                         # website_crm: website form leads
    'xammer_livechat_ai.utm_medium_website_chatbot',  # Xammer chatbot leads (when installed)
)
SECTION_LAYOUT = {
    # xmlid: (sequence, coming soon)
    'marketing_section_overview': (10, False),
    'marketing_section_tracking': (15, False),
    'marketing_section_pipeline': (20, False),
    'marketing_section_website': (30, True),
}


def flag_default_marketing_mediums(env):
    for xmlid in DEFAULT_MARKETING_MEDIUMS:
        medium = env.ref(xmlid, raise_if_not_found=False)
        if medium:
            medium.sudo().xammer_marketing = True


def apply_section_layout(env):
    for name, (sequence, coming_soon) in SECTION_LAYOUT.items():
        section = env.ref('xammer_dashboard_marketing.%s' % name, raise_if_not_found=False)
        if section:
            section.write({'sequence': sequence, 'coming_soon': coming_soon})


def post_init_hook(env):
    flag_default_marketing_mediums(env)
    apply_section_layout(env)
