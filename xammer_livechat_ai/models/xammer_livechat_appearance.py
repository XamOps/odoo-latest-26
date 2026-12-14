# -*- coding: utf-8 -*-
"""Visual theme of the native Live Chat widget.

A theme is linked to Live Chat channels (``im_livechat.channel.xammer_appearance_id``). Its values are sent to the
widget with the channel options (``_get_channel_infos``) as CSS custom properties and a few data attributes; the
stylesheet ``static/src/embed/appearance.scss`` only reads those variables, so no value is hard-coded in the
components. The same payload drives the live preview of the backend form.
"""
import base64

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import file_open, html_escape
from odoo.tools.mimetypes import guess_mimetype

from ..services.appearance_utils import (
    CONTRAST_TEXT, CONTRAST_UI, contrast_ratio, is_font_family, is_hex_color, normalize_hex,
)

# --------------------------------------------------------------------------------------------- presets
# Xammer design tokens (xammer.com dark and light themes).
PRESETS = {
    'dark': {
        'launcher_bg_color': '#bb86fc', 'launcher_bg_color2': '#58a6ff', 'launcher_icon_color': '#0d1117',
        'notification_bg_color': '#161b22', 'notification_text_color': '#e0e0e0',
        'header_bg_color': '#161b22', 'header_bg_color2': False, 'header_text_color': '#e0e0e0',
        'header_icon_color': '#c9d1d9', 'status_color': '#3fb950',
        'ai_bubble_bg_color': '#1f2833', 'ai_bubble_text_color': '#e0e0e0', 'ai_bubble_border_color': '#30363d',
        'visitor_bubble_bg_color': '#58a6ff', 'visitor_bubble_text_color': '#0d1117',
        'visitor_bubble_border_color': '#58a6ff',
        'chat_bg_color': '#0d1117',
        'input_bg_color': '#161b22', 'input_text_color': '#e0e0e0', 'input_placeholder_color': '#8b949e',
        'input_border_color': '#30363d', 'send_button_bg_color': '#bb86fc', 'send_button_icon_color': '#0d1117',
        'form_field_bg_color': '#161b22', 'form_field_text_color': '#e0e0e0', 'form_label_color': '#c9d1d9',
        'form_border_color': '#30363d', 'form_focus_color': '#58a6ff',
        'submit_bg_color': '#bb86fc', 'submit_text_color': '#0d1117',
        'button_bg_color': '#1f2833', 'button_text_color': '#e0e0e0', 'button_border_color': '#30363d',
        'quick_reply_bg_color': '#161b22', 'quick_reply_text_color': '#bb86fc', 'quick_reply_border_color': '#bb86fc',
        'quick_reply_hover_bg_color': '#bb86fc', 'quick_reply_hover_text_color': '#0d1117',
        'card_bg_color': '#161b22', 'card_text_color': '#e0e0e0', 'card_border_color': '#30363d',
        'card_selected_color': '#bb86fc',
        'error_color': '#f85149', 'success_color': '#3fb950',
    },
    'light': {
        'launcher_bg_color': '#7c3aed', 'launcher_bg_color2': '#2563eb', 'launcher_icon_color': '#ffffff',
        'notification_bg_color': '#ffffff', 'notification_text_color': '#0d1117',
        'header_bg_color': '#ffffff', 'header_bg_color2': False, 'header_text_color': '#0d1117',
        'header_icon_color': '#24292f', 'status_color': '#16a34a',
        'ai_bubble_bg_color': '#ebeef7', 'ai_bubble_text_color': '#0d1117', 'ai_bubble_border_color': '#d0d7de',
        'visitor_bubble_bg_color': '#2563eb', 'visitor_bubble_text_color': '#ffffff',
        'visitor_bubble_border_color': '#2563eb',
        'chat_bg_color': '#f4f6fa',
        'input_bg_color': '#ffffff', 'input_text_color': '#0d1117', 'input_placeholder_color': '#6e7781',
        'input_border_color': '#d0d7de', 'send_button_bg_color': '#7c3aed', 'send_button_icon_color': '#ffffff',
        'form_field_bg_color': '#ffffff', 'form_field_text_color': '#0d1117', 'form_label_color': '#24292f',
        'form_border_color': '#d0d7de', 'form_focus_color': '#2563eb',
        'submit_bg_color': '#2563eb', 'submit_text_color': '#ffffff',
        'button_bg_color': '#ffffff', 'button_text_color': '#24292f', 'button_border_color': '#d0d7de',
        'quick_reply_bg_color': '#ffffff', 'quick_reply_text_color': '#7c3aed', 'quick_reply_border_color': '#7c3aed',
        'quick_reply_hover_bg_color': '#7c3aed', 'quick_reply_hover_text_color': '#ffffff',
        'card_bg_color': '#ffffff', 'card_text_color': '#0d1117', 'card_border_color': '#d0d7de',
        'card_selected_color': '#7c3aed',
        'error_color': '#cf222e', 'success_color': '#1a7f37',
    },
}
DEFAULT_MODE = 'dark'
PRESET_FIELDS = list(PRESETS[DEFAULT_MODE])
OPTIONAL_COLORS = {'launcher_bg_color2', 'header_bg_color2'}

# (field, minimum, maximum) for numeric properties
RANGES = {
    'launcher_size': (40, 96), 'launcher_icon_size': (14, 48),
    'launcher_offset_x': (0, 200), 'launcher_offset_y': (0, 200),
    'ai_bubble_radius': (0, 32), 'visitor_bubble_radius': (0, 32),
    'chat_bg_image_opacity': (0, 100), 'chat_window_opacity': (85, 100),
    'font_size': (12, 20), 'line_height': (1.0, 2.0),
    'input_radius': (0, 32), 'form_radius': (0, 24), 'button_radius': (0, 32),
    'quick_reply_radius': (0, 32), 'card_radius': (0, 24),
    'window_width': (300, 600), 'window_height': (400, 900), 'window_radius': (0, 32),
    'message_gap': (0, 24), 'thread_padding': (0, 32),
    'transition_ms': (0, 1000),
}
NATIVE_LAUNCHER_OFFSET = (25, 10)  # px, ChatHub defaults (right, bottom)

# Text / UI colour pairs checked against WCAG: (foreground, backgrounds, minimum ratio, label)
CONTRAST_PAIRS = [
    ('launcher_icon_color', ('launcher_bg_color', 'launcher_bg_color2'), CONTRAST_UI, 'Launcher icon'),
    ('notification_text_color', ('notification_bg_color',), CONTRAST_TEXT, 'Launcher notification text'),
    ('header_text_color', ('header_bg_color', 'header_bg_color2'), CONTRAST_TEXT, 'Header text'),
    ('header_icon_color', ('header_bg_color', 'header_bg_color2'), CONTRAST_UI, 'Header icons'),
    ('ai_bubble_text_color', ('ai_bubble_bg_color',), CONTRAST_TEXT, 'AI message text'),
    ('visitor_bubble_text_color', ('visitor_bubble_bg_color',), CONTRAST_TEXT, 'Visitor message text'),
    ('input_text_color', ('input_bg_color',), CONTRAST_TEXT, 'Input text'),
    ('input_placeholder_color', ('input_bg_color',), CONTRAST_TEXT, 'Input placeholder'),
    ('send_button_icon_color', ('send_button_bg_color',), CONTRAST_UI, 'Send button icon'),
    ('form_field_text_color', ('form_field_bg_color',), CONTRAST_TEXT, 'Form field text'),
    ('form_label_color', ('chat_bg_color',), CONTRAST_TEXT, 'Form labels'),
    ('form_focus_color', ('form_field_bg_color',), CONTRAST_UI, 'Form focus ring'),
    ('submit_text_color', ('submit_bg_color',), CONTRAST_TEXT, 'Submit button text'),
    ('button_text_color', ('button_bg_color',), CONTRAST_TEXT, 'Button text'),
    ('quick_reply_text_color', ('quick_reply_bg_color',), CONTRAST_TEXT, 'Quick reply text'),
    ('quick_reply_hover_text_color', ('quick_reply_hover_bg_color',), CONTRAST_TEXT, 'Quick reply text (hover)'),
    ('card_text_color', ('card_bg_color',), CONTRAST_TEXT, 'Card text'),
    ('error_color', ('chat_bg_color',), CONTRAST_TEXT, 'Validation message'),
]

FONT_STACKS = {
    'inter': "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
    'system': "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
    'roboto': "Roboto, 'Helvetica Neue', Arial, sans-serif",
    'open_sans': "'Open Sans', 'Helvetica Neue', Arial, sans-serif",
    'lato': "Lato, 'Helvetica Neue', Arial, sans-serif",
    'poppins': "Poppins, 'Helvetica Neue', Arial, sans-serif",
    'montserrat': "Montserrat, 'Helvetica Neue', Arial, sans-serif",
    'arial': "Arial, Helvetica, sans-serif",
    'georgia': "Georgia, 'Times New Roman', serif",
    'inherit': 'inherit',
}
LAUNCHER_ICONS = {
    'commenting': 'fa-commenting', 'comments': 'fa-comments', 'comment': 'fa-comment-o',
    'robot': 'fa-android', 'headset': 'fa-headphones', 'question': 'fa-question-circle',
    'paper_plane': 'fa-paper-plane',
}
SHADOWS = {
    'none': 'none',
    'sm': '0 2px 8px rgba(0, 0, 0, 0.18)',
    'md': '0 8px 24px rgba(0, 0, 0, 0.28)',
    'lg': '0 16px 48px rgba(0, 0, 0, 0.4)',
}
IMAGE_FIELDS = ('logo', 'ai_avatar', 'launcher_icon_image', 'chat_bg_image')
TEXT_FIELDS = ('bot_name', 'subtitle', 'welcome_text', 'status_text', 'input_placeholder')
DEFAULT_IMAGE_FILE = 'xammer_livechat_ai/static/img/xammer_mark.png'


def _px(value):
    return '%dpx' % value


def _gradient(color, color2):
    return 'linear-gradient(135deg, %s 0%%, %s 100%%)' % (color, color2) if color2 else 'none'


class XammerLivechatAppearance(models.Model):
    _name = 'xammer.livechat.appearance'
    _description = 'AI Chatbot Appearance'
    _order = 'sequence, id'

    name = fields.Char(required=True, default='Xammer')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    channel_ids = fields.One2many('im_livechat.channel', 'xammer_appearance_id', string='Live Chat Channels')
    # Editable view of channel_ids: removing a tag only unlinks the channel (an One2many tag would delete it).
    assigned_channel_ids = fields.Many2many(
        'im_livechat.channel', string='Used by Channels', compute='_compute_assigned_channel_ids',
        inverse='_inverse_assigned_channel_ids')
    theme_mode = fields.Selection(
        [('dark', 'Dark'), ('light', 'Light'), ('custom', 'Custom')], string='Theme Mode',
        required=True, default=DEFAULT_MODE,
        help='Dark and Light apply the Xammer palettes. Changing any colour switches the theme to Custom.')

    # 1. Branding
    logo = fields.Image('Logo', max_width=256, max_height=256)
    bot_name = fields.Char('Chatbot Name', default='Xammer Assistant', translate=True,
                           help='Shown in the header while the chatbot answers. After a handover to a human, the '
                                'operator name is shown instead.')
    subtitle = fields.Char('Subtitle', default='AI assistant · replies instantly', translate=True)
    welcome_text = fields.Char('Welcome Text', default='Hi! Ask me anything about Xammer.', translate=True,
                               help='Notification bubble shown next to the launcher.')

    # 2. Launcher
    launcher_bg_color = fields.Char('Launcher Color', required=True, default=PRESETS[DEFAULT_MODE]['launcher_bg_color'])
    launcher_bg_color2 = fields.Char('Launcher Gradient End', default=PRESETS[DEFAULT_MODE]['launcher_bg_color2'],
                                     help='Leave empty for a solid colour.')
    launcher_icon_color = fields.Char('Launcher Icon Color', required=True,
                                      default=PRESETS[DEFAULT_MODE]['launcher_icon_color'])
    launcher_icon = fields.Selection(
        [('commenting', 'Speech bubble'), ('comments', 'Conversation'), ('comment', 'Outline bubble'),
         ('robot', 'Robot'), ('headset', 'Headset'), ('question', 'Question mark'), ('paper_plane', 'Paper plane'),
         ('custom_image', 'Custom image')], string='Launcher Icon', required=True, default='commenting')
    launcher_icon_image = fields.Image('Launcher Image', max_width=128, max_height=128)
    launcher_size = fields.Integer('Launcher Size (px)', default=56, required=True)
    launcher_icon_size = fields.Integer('Launcher Icon Size (px)', default=22, required=True)
    launcher_shape = fields.Selection([('circle', 'Circle'), ('rounded', 'Rounded square'), ('square', 'Square')],
                                      required=True, default='circle')
    launcher_position = fields.Selection([('right', 'Bottom right'), ('left', 'Bottom left')], string='Position',
                                         required=True, default='right')
    launcher_offset_x = fields.Integer('Side Offset (px)', default=NATIVE_LAUNCHER_OFFSET[0], required=True)
    launcher_offset_y = fields.Integer('Bottom Offset (px)', default=NATIVE_LAUNCHER_OFFSET[1], required=True)
    notification_mode = fields.Selection(
        [('rule', 'As set on the channel rule'), ('always', 'Always show'), ('never', 'Never show')],
        string='Notification Bubble', required=True, default='rule')
    notification_bg_color = fields.Char('Notification Background', required=True,
                                        default=PRESETS[DEFAULT_MODE]['notification_bg_color'])
    notification_text_color = fields.Char('Notification Text', required=True,
                                          default=PRESETS[DEFAULT_MODE]['notification_text_color'])

    # 3. Header
    header_bg_color = fields.Char('Header Background', required=True, default=PRESETS[DEFAULT_MODE]['header_bg_color'])
    header_bg_color2 = fields.Char('Header Gradient End', help='Leave empty for a solid colour.')
    header_text_color = fields.Char('Header Text', required=True, default=PRESETS[DEFAULT_MODE]['header_text_color'])
    header_icon_color = fields.Char('Header Icons', required=True, default=PRESETS[DEFAULT_MODE]['header_icon_color'])
    header_show_logo = fields.Boolean('Show Logo in Header', default=True)
    show_status = fields.Boolean('Show Status Indicator', default=True)
    status_text = fields.Char('Status Text', default='Online', translate=True)
    status_color = fields.Char('Status Color', required=True, default=PRESETS[DEFAULT_MODE]['status_color'])

    # 4. AI messages
    ai_bubble_bg_color = fields.Char('AI Bubble Background', required=True,
                                     default=PRESETS[DEFAULT_MODE]['ai_bubble_bg_color'])
    ai_bubble_text_color = fields.Char('AI Bubble Text', required=True,
                                       default=PRESETS[DEFAULT_MODE]['ai_bubble_text_color'])
    ai_bubble_border_color = fields.Char('AI Bubble Border', required=True,
                                         default=PRESETS[DEFAULT_MODE]['ai_bubble_border_color'])
    ai_bubble_radius = fields.Integer('AI Bubble Radius (px)', default=14, required=True)
    ai_avatar = fields.Image('AI Avatar', max_width=128, max_height=128,
                             help='Replaces the chatbot operator picture next to chatbot messages.')
    show_avatars = fields.Boolean('Show Avatars', default=True)
    show_bubble_tail = fields.Boolean('Show Bubble Tail', default=True)

    # 5. Visitor messages
    visitor_bubble_bg_color = fields.Char('Visitor Bubble Background', required=True,
                                          default=PRESETS[DEFAULT_MODE]['visitor_bubble_bg_color'])
    visitor_bubble_text_color = fields.Char('Visitor Bubble Text', required=True,
                                            default=PRESETS[DEFAULT_MODE]['visitor_bubble_text_color'])
    visitor_bubble_border_color = fields.Char('Visitor Bubble Border', required=True,
                                              default=PRESETS[DEFAULT_MODE]['visitor_bubble_border_color'])
    visitor_bubble_radius = fields.Integer('Visitor Bubble Radius (px)', default=14, required=True)
    visitor_alignment = fields.Selection([('left', 'Left'), ('right', 'Right')], string='Visitor Alignment',
                                         required=True, default='right')

    # 6. Chat background
    chat_bg_color = fields.Char('Chat Background', required=True, default=PRESETS[DEFAULT_MODE]['chat_bg_color'])
    chat_bg_image = fields.Image('Background Image', max_width=1600, max_height=1600)
    chat_bg_image_opacity = fields.Integer('Image Opacity (%)', default=15, required=True)
    chat_window_opacity = fields.Integer('Window Opacity (%)', default=100, required=True,
                                         help='Below 100 the page shows through the chat window.')

    # 7. Typography
    font_family = fields.Selection(
        [('inter', 'Inter'), ('system', 'System UI'), ('roboto', 'Roboto'), ('open_sans', 'Open Sans'),
         ('lato', 'Lato'), ('poppins', 'Poppins'), ('montserrat', 'Montserrat'), ('arial', 'Arial'),
         ('georgia', 'Georgia'), ('inherit', 'Same as the website'), ('custom', 'Custom')],
        string='Font Family', required=True, default='inter',
        help='The font must be available on the page showing the chat (loaded by the website); otherwise the '
             'next font of the list is used.')
    font_family_custom = fields.Char('Custom Font Stack', help="For example: 'Nunito', Arial, sans-serif")
    font_size = fields.Integer('Font Size (px)', default=14, required=True)
    font_weight = fields.Selection([('300', 'Light'), ('400', 'Regular'), ('500', 'Medium'), ('600', 'Semi-bold'),
                                    ('700', 'Bold')], string='Font Weight', required=True, default='400')
    line_height = fields.Float('Line Height', default=1.5, required=True, digits=(3, 2))

    # 8. Input area
    input_bg_color = fields.Char('Input Background', required=True, default=PRESETS[DEFAULT_MODE]['input_bg_color'])
    input_text_color = fields.Char('Input Text', required=True, default=PRESETS[DEFAULT_MODE]['input_text_color'])
    input_placeholder_color = fields.Char('Placeholder Color', required=True,
                                          default=PRESETS[DEFAULT_MODE]['input_placeholder_color'])
    input_placeholder = fields.Char('Placeholder Text', default='Type your message…', translate=True)
    input_border_color = fields.Char('Input Border', required=True, default=PRESETS[DEFAULT_MODE]['input_border_color'])
    input_radius = fields.Integer('Input Radius (px)', default=14, required=True)
    send_button_bg_color = fields.Char('Send Button', required=True,
                                       default=PRESETS[DEFAULT_MODE]['send_button_bg_color'])
    send_button_icon_color = fields.Char('Send Button Icon', required=True,
                                         default=PRESETS[DEFAULT_MODE]['send_button_icon_color'])

    # 9. Forms
    form_field_bg_color = fields.Char('Field Background', required=True,
                                      default=PRESETS[DEFAULT_MODE]['form_field_bg_color'])
    form_field_text_color = fields.Char('Field Text', required=True,
                                        default=PRESETS[DEFAULT_MODE]['form_field_text_color'])
    form_label_color = fields.Char('Labels', required=True, default=PRESETS[DEFAULT_MODE]['form_label_color'])
    form_border_color = fields.Char('Field Border', required=True, default=PRESETS[DEFAULT_MODE]['form_border_color'])
    form_focus_color = fields.Char('Focus Color', required=True, default=PRESETS[DEFAULT_MODE]['form_focus_color'])
    form_radius = fields.Integer('Field Radius (px)', default=8, required=True)
    submit_bg_color = fields.Char('Submit Button', required=True, default=PRESETS[DEFAULT_MODE]['submit_bg_color'])
    submit_text_color = fields.Char('Submit Button Text', required=True,
                                    default=PRESETS[DEFAULT_MODE]['submit_text_color'])

    # 10. Interactive elements
    button_bg_color = fields.Char('Button Background', required=True, default=PRESETS[DEFAULT_MODE]['button_bg_color'])
    button_text_color = fields.Char('Button Text', required=True, default=PRESETS[DEFAULT_MODE]['button_text_color'])
    button_border_color = fields.Char('Button Border', required=True,
                                      default=PRESETS[DEFAULT_MODE]['button_border_color'])
    button_radius = fields.Integer('Button Radius (px)', default=8, required=True)
    answer_layout = fields.Selection(
        [('list', 'Full-width list'), ('chips', 'Chips'), ('cards', 'Cards (two columns)')],
        string='Quick Reply Layout', required=True, default='chips',
        help='Layout of the chatbot answer choices.')
    quick_reply_bg_color = fields.Char('Quick Reply Background', required=True,
                                       default=PRESETS[DEFAULT_MODE]['quick_reply_bg_color'])
    quick_reply_text_color = fields.Char('Quick Reply Text', required=True,
                                         default=PRESETS[DEFAULT_MODE]['quick_reply_text_color'])
    quick_reply_border_color = fields.Char('Quick Reply Border', required=True,
                                           default=PRESETS[DEFAULT_MODE]['quick_reply_border_color'])
    quick_reply_hover_bg_color = fields.Char('Quick Reply Hover Background', required=True,
                                             default=PRESETS[DEFAULT_MODE]['quick_reply_hover_bg_color'])
    quick_reply_hover_text_color = fields.Char('Quick Reply Hover Text', required=True,
                                               default=PRESETS[DEFAULT_MODE]['quick_reply_hover_text_color'])
    quick_reply_radius = fields.Integer('Quick Reply Radius (px)', default=20, required=True)
    card_bg_color = fields.Char('Card Background', required=True, default=PRESETS[DEFAULT_MODE]['card_bg_color'])
    card_text_color = fields.Char('Card Text', required=True, default=PRESETS[DEFAULT_MODE]['card_text_color'])
    card_border_color = fields.Char('Card Border', required=True, default=PRESETS[DEFAULT_MODE]['card_border_color'])
    card_selected_color = fields.Char('Card Selected / Hover', required=True,
                                      default=PRESETS[DEFAULT_MODE]['card_selected_color'])
    card_radius = fields.Integer('Card Radius (px)', default=12, required=True)
    error_color = fields.Char('Validation Error', required=True, default=PRESETS[DEFAULT_MODE]['error_color'])
    success_color = fields.Char('Success', required=True, default=PRESETS[DEFAULT_MODE]['success_color'])

    # 11. Layout
    window_width = fields.Integer('Window Width (px)', default=380, required=True)
    window_height = fields.Integer('Window Height (px)', default=600, required=True)
    window_radius = fields.Integer('Window Radius (px)', default=16, required=True)
    message_gap = fields.Integer('Message Spacing (px)', default=6, required=True)
    thread_padding = fields.Integer('Inner Padding (px)', default=8, required=True)
    mobile_fullscreen = fields.Boolean('Full Screen on Mobile', default=True,
                                       help='On phones the conversation uses the whole screen (native behaviour). '
                                            'Untick to keep the configured window size, limited to the screen.')

    # 12. Effects
    shadow = fields.Selection([('none', 'None'), ('sm', 'Small'), ('md', 'Medium'), ('lg', 'Large')],
                              required=True, default='lg')
    transition_ms = fields.Integer('Transition Duration (ms)', default=250, required=True)
    hover_effect = fields.Selection([('none', 'None'), ('lift', 'Lift'), ('glow', 'Glow'), ('darken', 'Darken')],
                                    string='Hover Effect', required=True, default='lift')
    open_animation = fields.Selection(
        [('none', 'None'), ('fade', 'Fade'), ('slide_up', 'Slide up'), ('scale', 'Zoom')],
        string='Opening Animation', required=True, default='slide_up')
    close_animation = fields.Selection(
        [('none', 'None'), ('fade', 'Fade'), ('slide_down', 'Slide down'), ('scale', 'Zoom')],
        string='Closing Animation', required=True, default='fade')

    # Computed
    custom_position = fields.Boolean(compute='_compute_custom_position')
    contrast_report = fields.Html(compute='_compute_contrast_report', sanitize=False)
    preview_payload = fields.Json(compute='_compute_preview_payload')

    # ----------------------------------------------------------------------------------------- compute
    @api.depends('channel_ids')
    def _compute_assigned_channel_ids(self):
        for rec in self:
            rec.assigned_channel_ids = rec.channel_ids

    def _inverse_assigned_channel_ids(self):
        # sudo: only the theme link is written; theme editors (Live Chat or Settings administrators) may not have
        # write access on every channel field.
        for rec in self:
            (rec.channel_ids - rec.assigned_channel_ids).sudo().write({'xammer_appearance_id': False})
            (rec.assigned_channel_ids - rec.channel_ids).sudo().write({'xammer_appearance_id': rec.id})

    @api.depends('launcher_position', 'launcher_offset_x', 'launcher_offset_y')
    def _compute_custom_position(self):
        for rec in self:
            rec.custom_position = (rec.launcher_position == 'left'
                                   or (rec.launcher_offset_x, rec.launcher_offset_y) != NATIVE_LAUNCHER_OFFSET)

    @api.depends(*PRESET_FIELDS)
    def _compute_contrast_report(self):
        for rec in self:
            rows = []
            for label, ratio, minimum in rec._contrast_results():
                ok = ratio >= minimum
                rows.append(
                    '<tr><td>%s</td><td class="text-end">%.2f : 1</td><td class="text-end">%.1f</td>'
                    '<td class="%s">%s</td></tr>' % (
                        html_escape(label), ratio, minimum, 'text-success' if ok else 'text-danger fw-bold',
                        html_escape(_('Pass') if ok else _('Too low'))))
            rec.contrast_report = (
                '<table class="table table-sm o_xm_contrast_table mb-0"><thead><tr><th>%s</th>'
                '<th class="text-end">%s</th><th class="text-end">%s</th><th></th></tr></thead><tbody>%s</tbody>'
                '</table>' % (html_escape(_('Element')), html_escape(_('Contrast')), html_escape(_('Minimum')),
                              ''.join(rows)))

    @api.depends(lambda self: self._payload_depends())
    def _compute_preview_payload(self):
        for rec in self:
            rec.preview_payload = rec._get_appearance_payload(preview=True)

    @api.model
    def _payload_depends(self):
        return self._style_field_names()

    @api.model
    def _style_field_names(self):
        """Stored fields that define the look of the widget."""
        skip = {'name', 'sequence', 'active', 'channel_ids', 'assigned_channel_ids',
                'id', 'create_uid', 'create_date', 'write_uid', 'write_date'}
        return [name for name, field in self._fields.items() if field.store and name not in skip]

    # ----------------------------------------------------------------------------------------- validation
    def _contrast_results(self):
        """[(label, worst ratio, minimum)] for every checked pair whose colours are valid."""
        self.ensure_one()
        results = []
        for fg_name, bg_names, minimum, label in CONTRAST_PAIRS:
            fg = self[fg_name]
            backgrounds = [self[name] for name in bg_names if self[name]]
            if not is_hex_color(fg) or not backgrounds or not all(is_hex_color(bg) for bg in backgrounds):
                continue
            results.append((label, min(contrast_ratio(fg, bg) for bg in backgrounds), minimum))
        return results

    @api.constrains(*PRESET_FIELDS)
    def _check_colors(self):
        for rec in self:
            for name in PRESET_FIELDS:
                value = rec[name]
                if not value and name in OPTIONAL_COLORS:
                    continue
                if not is_hex_color(value):
                    raise ValidationError(_(
                        '"%(field)s" must be a hexadecimal colour such as #1f2833 (current value: %(value)s).',
                        field=rec._fields[name].string, value=value or _('empty')))
            failing = [(label, ratio, minimum) for label, ratio, minimum in rec._contrast_results() if ratio < minimum]
            if failing:
                raise ValidationError(_(
                    'Some colour combinations are too hard to read (WCAG 2.1):\n%s\n'
                    'Text needs a contrast of at least 4.5:1, icons and buttons 3:1.',
                    '\n'.join('• %s: %.2f:1 (minimum %.1f:1)' % row for row in failing)))

    @api.constrains(*RANGES)
    def _check_ranges(self):
        for rec in self:
            for name, (minimum, maximum) in RANGES.items():
                if not minimum <= rec[name] <= maximum:
                    raise ValidationError(_(
                        '"%(field)s" must be between %(min)s and %(max)s.',
                        field=rec._fields[name].string, min=minimum, max=maximum))

    @api.constrains('font_family', 'font_family_custom')
    def _check_font(self):
        for rec in self:
            if rec.font_family == 'custom' and not is_font_family(rec.font_family_custom or ''):
                raise ValidationError(_(
                    'The custom font stack may only contain font names, spaces, commas, quotes and hyphens, '
                    "for example: 'Nunito', Arial, sans-serif"))

    @api.constrains(*TEXT_FIELDS)
    def _check_texts(self):
        # The native loader writes the channel options into a <script> element with json.dumps, which does not
        # escape "</script>": angle brackets are refused so a text can never end that element.
        languages = [code for code, _name in self.env['res.lang'].get_installed()]
        for rec in self:
            for lang in languages:
                localized = rec.with_context(lang=lang)
                for name in TEXT_FIELDS:
                    value = localized[name]
                    if value and ('<' in value or '>' in value):
                        raise ValidationError(_(
                            '"%(field)s" cannot contain the characters < or > (language: %(lang)s).',
                            field=rec._fields[name].string, lang=lang))

    @api.constrains('launcher_icon', 'launcher_icon_image')
    def _check_launcher_image(self):
        for rec in self:
            if rec.launcher_icon == 'custom_image' and not rec.launcher_icon_image:
                raise ValidationError(_('Upload a launcher image or choose one of the built-in icons.'))

    # ----------------------------------------------------------------------------------------- write
    def _normalize_vals(self, vals):
        for name in PRESET_FIELDS:
            if isinstance(vals.get(name), str):
                vals[name] = normalize_hex(vals[name]) if is_hex_color(vals[name].strip()) else vals[name].strip()
        return vals

    def _matches_preset(self, mode):
        self.ensure_one()
        preset = PRESETS.get(mode)
        return bool(preset) and all((self[name] or False) == (preset[name] or False) for name in PRESET_FIELDS)

    def _sync_theme_mode(self):
        """A theme whose colours no longer match its preset is a custom theme."""
        for rec in self:
            if rec.theme_mode != 'custom' and not rec._matches_preset(rec.theme_mode):
                super(XammerLivechatAppearance, rec).write({'theme_mode': 'custom'})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalize_vals(vals)
            mode = vals.get('theme_mode', DEFAULT_MODE)
            for name, value in PRESETS.get(mode, {}).items():
                vals.setdefault(name, value)
        records = super().create(vals_list)
        records._sync_theme_mode()
        return records

    def write(self, vals):
        self._normalize_vals(vals)
        # Choosing Dark or Light applies its palette; colours sent with it (form onchange) take precedence.
        for name, value in PRESETS.get(vals.get('theme_mode'), {}).items():
            vals.setdefault(name, value)
        result = super().write(vals)
        if any(name in vals for name in PRESET_FIELDS + ['theme_mode']):
            self._sync_theme_mode()
        return result

    @api.onchange('theme_mode')
    def _onchange_theme_mode(self):
        for name, value in PRESETS.get(self.theme_mode, {}).items():
            self[name] = value

    @api.onchange(*PRESET_FIELDS)
    def _onchange_colors(self):
        if self.theme_mode != 'custom' and not self._matches_preset(self.theme_mode):
            self.theme_mode = 'custom'

    # ----------------------------------------------------------------------------------------- actions
    @api.model
    def _default_image(self):
        with file_open(DEFAULT_IMAGE_FILE, 'rb') as image:
            return base64.b64encode(image.read())

    def action_reset_to_default(self):
        """Restore the Xammer default theme (dark palette, default sizes, texts and images)."""
        names = self._style_field_names()
        defaults = self.default_get(names)
        values = {name: defaults.get(name, False) for name in names}
        values.update(PRESETS[DEFAULT_MODE], theme_mode=DEFAULT_MODE)
        image = self._default_image()
        values.update(logo=image, ai_avatar=image)
        self.write(values)
        # Translatable texts: the default applies to every language, not only the current one.
        languages = [code for code, _name in self.env['res.lang'].get_installed()]
        for rec in self:
            for name in TEXT_FIELDS:
                rec.update_field_translations(name, {lang: values[name] or '' for lang in languages})
        return True

    def action_apply_preset(self):
        for rec in self:
            if rec.theme_mode in PRESETS:
                rec.write(dict(PRESETS[rec.theme_mode]))
        return True

    # ----------------------------------------------------------------------------------------- payload
    def _image_url(self, field_name, preview):
        self.ensure_one()
        # The web client reads with bin_size=True, which returns "12 Kb" instead of the image data.
        value = self.with_context(bin_size=False)[field_name]
        if not value:
            return False
        saved = self._origin.with_context(bin_size=False)[field_name] if self._origin else False
        if preview and value != saved:
            # Unsaved upload: data URI (the route only knows saved images).
            text = value.decode() if isinstance(value, bytes) else value
            mimetype = guess_mimetype(base64.b64decode(text[:64]), default='image/png')
            return 'data:%s;base64,%s' % (mimetype, text)
        record = self._origin or self
        unique = fields.Datetime.to_string(record.write_date or fields.Datetime.now()).replace(' ', 'T')
        # Relative path: the widget prefixes the Odoo server origin (also on external sites).
        return '/xammer_livechat_ai/appearance/%s/%s?unique=%s' % (record.id, field_name, unique)

    def _font_stack(self):
        if self.font_family == 'custom' and is_font_family(self.font_family_custom or ''):
            return self.font_family_custom
        return FONT_STACKS.get(self.font_family, FONT_STACKS['inter'])

    def _get_appearance_payload(self, preview=False):
        """Everything the widget needs: CSS variables, data attributes, texts and images.

        All values come from validated fields (hex colours, bounded integers, selections), so they can be set as
        CSS custom properties as they are.
        """
        self.ensure_one()
        c = {name: (self[name] or False) for name in PRESET_FIELDS}
        images = {name: self._image_url(name, preview) for name in IMAGE_FIELDS}
        css_vars = {
            # launcher
            '--xm-launcher-bg': c['launcher_bg_color'],
            '--xm-launcher-bg-image': _gradient(c['launcher_bg_color'], c['launcher_bg_color2']),
            '--xm-launcher-icon-color': c['launcher_icon_color'],
            '--xm-launcher-size': _px(self.launcher_size),
            '--xm-launcher-icon-size': _px(self.launcher_icon_size),
            '--xm-launcher-radius': {'circle': '50%', 'rounded': '30%', 'square': '8px'}[self.launcher_shape],
            '--xm-launcher-offset-x': _px(self.launcher_offset_x),
            '--xm-launcher-offset-y': _px(self.launcher_offset_y),
            '--xm-notification-bg': c['notification_bg_color'],
            '--xm-notification-text': c['notification_text_color'],
            # header
            '--xm-header-bg': c['header_bg_color'],
            '--xm-header-bg-image': _gradient(c['header_bg_color'], c['header_bg_color2']),
            '--xm-header-text': c['header_text_color'],
            '--xm-header-icon': c['header_icon_color'],
            '--xm-status-color': c['status_color'],
            # messages
            '--xm-ai-bg': c['ai_bubble_bg_color'],
            '--xm-ai-text': c['ai_bubble_text_color'],
            '--xm-ai-border': c['ai_bubble_border_color'],
            '--xm-ai-radius': _px(self.ai_bubble_radius),
            '--xm-visitor-bg': c['visitor_bubble_bg_color'],
            '--xm-visitor-text': c['visitor_bubble_text_color'],
            '--xm-visitor-border': c['visitor_bubble_border_color'],
            '--xm-visitor-radius': _px(self.visitor_bubble_radius),
            # background
            '--xm-chat-bg': c['chat_bg_color'],
            '--xm-chat-bg-image-opacity': '%.2f' % (self.chat_bg_image_opacity / 100.0),
            '--xm-window-opacity': '%.2f' % (self.chat_window_opacity / 100.0),
            # typography
            '--xm-font-family': self._font_stack(),
            '--xm-font-size': _px(self.font_size),
            '--xm-font-weight': self.font_weight,
            '--xm-line-height': '%.2f' % self.line_height,
            # input
            '--xm-input-bg': c['input_bg_color'],
            '--xm-input-text': c['input_text_color'],
            '--xm-input-placeholder': c['input_placeholder_color'],
            '--xm-input-border': c['input_border_color'],
            '--xm-input-radius': _px(self.input_radius),
            '--xm-send-bg': c['send_button_bg_color'],
            '--xm-send-icon': c['send_button_icon_color'],
            # forms
            '--xm-field-bg': c['form_field_bg_color'],
            '--xm-field-text': c['form_field_text_color'],
            '--xm-label': c['form_label_color'],
            '--xm-field-border': c['form_border_color'],
            '--xm-focus': c['form_focus_color'],
            '--xm-field-radius': _px(self.form_radius),
            '--xm-submit-bg': c['submit_bg_color'],
            '--xm-submit-text': c['submit_text_color'],
            # interactive
            '--xm-button-bg': c['button_bg_color'],
            '--xm-button-text': c['button_text_color'],
            '--xm-button-border': c['button_border_color'],
            '--xm-button-radius': _px(self.button_radius),
            '--xm-reply-bg': c['quick_reply_bg_color'],
            '--xm-reply-text': c['quick_reply_text_color'],
            '--xm-reply-border': c['quick_reply_border_color'],
            '--xm-reply-hover-bg': c['quick_reply_hover_bg_color'],
            '--xm-reply-hover-text': c['quick_reply_hover_text_color'],
            '--xm-reply-radius': _px(self.quick_reply_radius),
            '--xm-card-bg': c['card_bg_color'],
            '--xm-card-text': c['card_text_color'],
            '--xm-card-border': c['card_border_color'],
            '--xm-card-selected': c['card_selected_color'],
            '--xm-card-radius': _px(self.card_radius),
            '--xm-error': c['error_color'],
            '--xm-success': c['success_color'],
            # layout and effects
            '--xm-window-width': _px(self.window_width),
            '--xm-window-height': _px(self.window_height),
            '--xm-window-radius': _px(self.window_radius),
            '--xm-message-gap': _px(self.message_gap),
            '--xm-thread-padding': _px(self.thread_padding),
            '--xm-shadow': SHADOWS[self.shadow],
            '--xm-transition': '%dms' % self.transition_ms,
        }
        attrs = {
            'data-xm-appearance': 'preview' if preview else str(self.id),
            'data-xm-mode': self.theme_mode,
            'data-xm-launcher-pos': self.launcher_position,
            'data-xm-custom-pos': '1' if self.custom_position else '0',
            'data-xm-visitor-align': self.visitor_alignment,
            'data-xm-answers': self.answer_layout,
            'data-xm-hover': self.hover_effect,
            'data-xm-open': self.open_animation,
            'data-xm-close': self.close_animation,
            'data-xm-avatars': '1' if self.show_avatars else '0',
            'data-xm-tail': '1' if self.show_bubble_tail else '0',
            'data-xm-mobile-full': '1' if self.mobile_fullscreen else '0',
            'data-xm-bg-image': '1' if images['chat_bg_image'] else '0',
        }
        return {
            'vars': css_vars,
            'attrs': attrs,
            # Texts end up in a <script> element of the loader (json.dumps does not escape "</"): angle brackets
            # are refused by _check_texts and stripped here as a second guard.
            'texts': {name: (self[name] or '').replace('<', '').replace('>', '') for name in TEXT_FIELDS},
            'flags': {
                'header_show_logo': self.header_show_logo,
                'show_status': self.show_status,
                'notification_mode': self.notification_mode,
            },
            'launcher_icon': LAUNCHER_ICONS.get(self.launcher_icon, LAUNCHER_ICONS['commenting']),
            'images': {
                'logo': images['logo'],
                'ai_avatar': images['ai_avatar'],
                'launcher_icon': images['launcher_icon_image'] if self.launcher_icon == 'custom_image' else False,
                'chat_bg': images['chat_bg_image'],
            },
            'close_ms': self.transition_ms if self.close_animation != 'none' else 0,
        }

    def _get_native_options(self):
        """Channel options read by the native widget templates (inline styles)."""
        self.ensure_one()
        return {
            'button_background_color': self.launcher_bg_color,
            'button_text_color': self.launcher_icon_color,
            'header_background_color': self.header_bg_color,
            'title_color': self.header_text_color,
        }
