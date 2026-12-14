def post_init_hook(env):
    """Apply theme_xammer to every website that has no theme yet.

    Websites that already use another theme are left untouched; switch them
    from Website > Configuration > Settings > Choose a theme.
    """
    theme = env.ref('base.module_theme_xammer')
    for website in env['website'].search([('theme_id', '=', False)]):
        env['theme.utils'].with_context(website_id=website.id)._reset_default_config()
        website.theme_id = theme
        theme._theme_load(website)
        env['theme.utils'].with_context(website_id=website.id)._post_copy(theme)
