# -*- coding: utf-8 -*-
from . import models


def uninstall_hook(env):
    """Give the CRM app back its default behaviour (first sub-menu) when this module is removed."""
    menu = env.ref('crm.crm_menu_root', raise_if_not_found=False)
    if menu:
        menu.action = False
