# -*- coding: utf-8 -*-


def post_init_hook(env):
    """When the Marketing dashboard is installed first, its own install step cannot flag this addon's
    "Website Chatbot" medium (it does not exist yet). Flag it here, so chatbot leads count as
    Marketing leads whatever the install order. Only configuration is touched."""
    Medium = env['utm.medium']
    medium = env.ref('xammer_livechat_ai.utm_medium_website_chatbot', raise_if_not_found=False)
    if medium and 'xammer_marketing' in Medium._fields:
        medium.sudo().xammer_marketing = True
