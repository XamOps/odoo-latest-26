# Xammer Dashboard

Reusable dashboard framework for Odoo 19 Community (Phase 1). No department integrations.

## Install

    odoo-bin -c config/odoo.conf -d <db> -i xammer_dashboard      # upgrade: -u xammer_dashboard

Menu: **Dashboards > Dashboards** (viewer), **Dashboards > Configuration > Dashboards / Sections / Widgets** (administrators).
A sample dashboard ("Sample Dashboard (sample data)") is installed as noupdate data. Archive or delete it in production.

## Security

* Groups: *Dashboard User* (read authorized dashboards), *Dashboard Administrator* (configure; implies User).
* A dashboard is visible to users in at least one of its Authorized Groups (implied groups count). With no group, only administrators see it.
* Enforced by ACLs and record rules on dashboard, section and widget. RPC methods `get_navigation` and `get_section_data` run as the calling user.
* Widget configuration is validated JSON data. It is never executed and never reaches SQL.

## Adding a data provider (in another module)

    class MyProvider(models.AbstractModel):
        _name = 'my.dashboard.provider'
        _inherit = ['xammer.dashboard.provider']
        _description = 'My provider'
        _provider_key = 'my_key'
        _provider_label = 'My data'
        @api.model
        def _validate_config(self, widget_type, config): ...
        @api.model
        def _get_data(self, widget_type, config, filters): ...

Do not use `sudo()` in providers. Payload formats are documented in `models/provider.py`.
New widget types: register `{component, span}` in the `xammer_dashboard.widgets` registry.

## Tests

    odoo-bin -c config/odoo.conf -d <scratch db> -i xammer_dashboard --test-tags /xammer_dashboard --stop-after-init

Browser tests need Chrome and the `websocket-client` Python package.

## Manual checklist

- [ ] Install and upgrade without errors.
- [ ] As administrator: create a dashboard, two sections, and one widget of each type; reorder with the handle; archive and restore a dashboard.
- [ ] Invalid widget JSON is rejected with a message.
- [ ] Assign a group to a dashboard: a user in that group sees it, a Dashboard User outside it does not, and a user without Dashboard User gets no Dashboards menu.
- [ ] Opening `/odoo/action-xammer_dashboard.xammer_dashboard_client_action` as an unauthorized user shows the empty state.
- [ ] Resize to desktop (>1200px) and tablet (768-1199px): the grid reflows, and the sidebar becomes a top strip below 992px.
- [ ] Date filter presets and custom range reload the data; a reversed range shows a message.
- [ ] Loading, empty (section without widgets) and error (stop the server, press Refresh) states show.
