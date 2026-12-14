# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request

from ..models.xammer_livechat_appearance import IMAGE_FIELDS

# No SVG: an SVG opened directly from this public route could run script.
RASTER_MIMETYPES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}


class XammerLivechatAppearanceController(http.Controller):

    @http.route('/xammer_livechat_ai/appearance/<int:appearance_id>/<string:field_name>',
                type='http', auth='public', cors='*', readonly=True)
    def appearance_image(self, appearance_id, field_name, **kwargs):
        """Images of a chat theme (logo, avatar, launcher, background) for the widget, also on external sites.

        Only the image fields of active themes are served; they are public by nature (shown to every visitor).
        """
        if field_name not in IMAGE_FIELDS:
            raise request.not_found()
        # sudo: public visitors read the presentation images of the chat widget
        appearance = request.env['xammer.livechat.appearance'].sudo().browse(appearance_id).exists()
        if not appearance or not appearance.active or not appearance[field_name]:
            raise request.not_found()
        stream = request.env['ir.binary']._get_image_stream_from(appearance, field_name)
        if stream.mimetype not in RASTER_MIMETYPES:
            raise request.not_found()
        return stream.get_response(max_age=86400 if kwargs.get('unique') else 0)
