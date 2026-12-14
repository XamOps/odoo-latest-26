# -*- coding: utf-8 -*-
from odoo import fields, models


class ImLivechatChannel(models.Model):
    _inherit = 'im_livechat.channel'

    xammer_appearance_id = fields.Many2one(
        'xammer.livechat.appearance', string='AI Chatbot Appearance', ondelete='set null', index='btree_not_null',
        help='Theme of the chat widget for this channel. Leave empty to keep the native Odoo look.')

    def _get_channel_infos(self):
        infos = super()._get_channel_infos()
        # sudo: the options are built for public visitors; the theme only holds presentation settings.
        appearance = self.sudo().xammer_appearance_id
        if appearance.active:
            infos.update(appearance._get_native_options())
            infos['xammer_appearance'] = appearance._get_appearance_payload()
        return infos
