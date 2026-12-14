# -*- coding: utf-8 -*-
"""Helpers for the chatbot appearance: value validation and WCAG colour contrast."""
import re

HEX_COLOR_RE = re.compile(r'^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')
# Font family list typed by an administrator: names, spaces, commas, quotes and hyphens only, so the value
# can never close the CSS declaration it is written into.
FONT_FAMILY_RE = re.compile(r'''^[A-Za-z0-9 ,'"\-]{1,120}$''')

# WCAG 2.1 minimum contrast ratios
CONTRAST_TEXT = 4.5      # normal text (1.4.3)
CONTRAST_UI = 3.0        # icons, large text and UI components (1.4.11)


def is_hex_color(value):
    return bool(value) and bool(HEX_COLOR_RE.match(value))


def normalize_hex(value):
    """'#AbC' -> '#aabbcc', '#A1B2C3' -> '#a1b2c3'."""
    value = value.strip().lower()
    if len(value) == 4:
        value = '#' + ''.join(c * 2 for c in value[1:])
    return value


def _channel(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color):
    value = normalize_hex(hex_color)
    r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(color_a, color_b):
    la, lb = relative_luminance(color_a), relative_luminance(color_b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def is_font_family(value):
    return bool(value) and bool(FONT_FAMILY_RE.match(value)) and value.count('"') % 2 == 0 and value.count("'") % 2 == 0
