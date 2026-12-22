# -*- coding: utf-8 -*-
{
    'name': 'Xammer AI Live Chat',
    'version': '19.0.1.4.0',
    'category': 'Website/Live Chat',
    'summary': 'AI answers (Google Gemini) inside the native Live Chat chatbot, with contact capture, CRM leads and limits',
    'description': """
Xammer AI Live Chat
===================
Adds an AI answer step and a contact capture step to the native Live Chat chatbot
scripts of Odoo Community.

* Gemini API called from the Odoo server only (key read from the server configuration file)
* Knowledge base: company profile, services and FAQs with keyword retrieval
* Mandatory conversational contact capture (name, email, phone, company, service)
* One CRM lead per conversation, native lead assignment and operator handover
* Per-conversation AI message cap and daily conversation cap per visitor
* AI turn log with token usage and estimated cost
* AI Chatbot Appearance: full theme of the native widget (colours, fonts, sizes, layout, animations) with a
  live preview, dark/light/custom modes, validation and colour-contrast checks
""",
    'author': 'Pixelwave Infotech',
    'website': 'https://pixelwaveinfotech.com',
    # website_crm_livechat (auto-installed with website + crm_livechat) also overrides the lead values;
    # depending on it guarantees the Xammer lead mapping is applied after it.
    'depends': ['website_livechat', 'crm_livechat', 'website_crm_livechat'],
    'external_dependencies': {'python': ['requests']},
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/xammer_ai_data.xml',
        'data/utm_data.xml',
        'data/xammer_appearance_data.xml',
        'views/xammer_ai_profile_views.xml',
        'views/xammer_ai_turn_views.xml',
        'views/xammer_ai_report_views.xml',
        'views/chatbot_script_step_views.xml',
        'views/crm_lead_views.xml',
        'views/res_config_settings_views.xml',
        'views/xammer_livechat_appearance_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'im_livechat.assets_embed_core': [
            'xammer_livechat_ai/static/src/appearance/**/*',
            'xammer_livechat_ai/static/src/core/**/*',
            'xammer_livechat_ai/static/src/embed/**/*',
        ],
        'web.assets_backend': [
            'xammer_livechat_ai/static/src/appearance/**/*',
            'xammer_livechat_ai/static/src/core/**/*',
            'xammer_livechat_ai/static/src/backend/**/*',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
