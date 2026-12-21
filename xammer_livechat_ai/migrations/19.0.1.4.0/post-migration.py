# -*- coding: utf-8 -*-
"""Give the leads the chatbot created before this version the "Website Chatbot" medium.

Only leads that are provably from the chatbot are touched: they carry the conversation they came
from (origin_channel_id) and either the AI capture flag or the UTM source of a chatbot script.
A lead that already has a medium is left alone. Nothing is guessed from names or descriptions.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE crm_lead
           SET medium_id = (
                SELECT res_id FROM ir_model_data
                 WHERE module = 'xammer_livechat_ai' AND name = 'utm_medium_website_chatbot')
         WHERE medium_id IS NULL
           AND origin_channel_id IS NOT NULL
           AND (xammer_capture IS TRUE
                OR source_id IN (SELECT source_id FROM chatbot_script WHERE source_id IS NOT NULL))
    """)
